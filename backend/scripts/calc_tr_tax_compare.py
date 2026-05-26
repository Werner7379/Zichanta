"""对照 TR 税单 / App Max / 1Y 口径重算盈亏。"""

import asyncio
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select

from app.database import AsyncSessionLocal
from app.models import PortfolioTransaction, TransactionType


def infer_class(name: str) -> str:
    u = (name or "").upper()
    if "ETF" in u or "UCITS" in u or "FUND" in u or "EQQQ" in u:
        return "FUND"
    if "OPTIONSSCHEIN" in u or "DERIVATIVE" in u or "WARRANT" in u or "FAKTOR" in u:
        return "DERIVATIVE"
    return "STOCK"


def tax_amount(tx: PortfolioTransaction) -> Decimal:
    return (tx.taxes or Decimal("0")).quantize(Decimal("0.01"))


@dataclass
class Lot:
    qty: Decimal
    cost_per: Decimal


@dataclass
class SymbolState:
    lots: deque = field(default_factory=deque)


def fifo_pnl_for_sells(txs, filter_fn):
    states: dict[str, SymbolState] = {}
    results = []
    for tx in txs:
        if tx.transaction_type not in (TransactionType.BUY, TransactionType.SELL):
            continue
        sym = (tx.symbol or "").upper()
        if not sym or sym in {"CASH", "EUR", "USD"}:
            continue
        cls = infer_class(tx.name)
        st = states.setdefault(sym, SymbolState())
        if tx.transaction_type == TransactionType.BUY:
            qty = tx.quantity
            if qty <= 0:
                continue
            cost = tx.total_amount + tx.fees
            st.lots.append(Lot(qty=qty, cost_per=(cost / qty)))
        elif tx.transaction_type == TransactionType.SELL:
            if not filter_fn(tx.executed_at):
                continue
            proceeds = tx.total_amount - tx.fees
            qty_left = tx.quantity
            cost_basis = Decimal("0")
            while qty_left > 0 and st.lots:
                lot = st.lots[0]
                take = min(qty_left, lot.qty)
                cost_basis += take * lot.cost_per
                lot.qty -= take
                qty_left -= take
                if lot.qty <= 0:
                    st.lots.popleft()
            pnl = (proceeds - cost_basis).quantize(Decimal("0.01"))
            tax = tax_amount(tx)
            results.append(
                {
                    "date": tx.executed_at.date().isoformat(),
                    "symbol": sym,
                    "name": (tx.name or "")[:50],
                    "class": cls,
                    "pnl_pretax": pnl,
                    "pnl_after_tax": (pnl - tax).quantize(Decimal("0.01")),
                    "tax": tax,
                }
            )
    return results


def summarize(sells, stock_only=False):
    items = [s for s in sells if (not stock_only or s["class"] == "STOCK")]
    net_pretax = sum(s["pnl_pretax"] for s in items)
    net_after = sum(s["pnl_after_tax"] for s in items)
    wins_pretax = sum(s["pnl_pretax"] for s in items if s["pnl_pretax"] > 0)
    losses_pretax = sum(s["pnl_pretax"] for s in items if s["pnl_pretax"] < 0)
    return {
        "count": len(items),
        "net_pretax": net_pretax.quantize(Decimal("0.01")),
        "net_after_tax": net_after.quantize(Decimal("0.01")),
        "gross_wins_pretax": wins_pretax.quantize(Decimal("0.01")),
        "gross_losses_pretax": losses_pretax.quantize(Decimal("0.01")),
    }


async def main() -> None:
    async with AsyncSessionLocal() as db:
        r = await db.execute(
            select(PortfolioTransaction).order_by(PortfolioTransaction.executed_at.asc())
        )
        txs = list(r.scalars().all())

    def in_2025(dt: datetime) -> bool:
        return dt.year == 2025

    def in_1y(dt: datetime) -> bool:
        start = datetime(2025, 5, 25, tzinfo=timezone.utc)
        end = datetime(2026, 5, 25, 23, 59, 59, tzinfo=timezone.utc)
        d = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        return start <= d <= end

    sells_2025 = fifo_pnl_for_sells(txs, in_2025)
    sells_1y = fifo_pnl_for_sells(txs, in_1y)
    sells_all = fifo_pnl_for_sells(txs, lambda _d: True)

    div_gross = Decimal("0")
    div_net = Decimal("0")
    interest_gross = Decimal("0")
    for tx in txs:
        if not in_2025(tx.executed_at):
            continue
        if tx.transaction_type == TransactionType.DIVIDEND:
            t = tax_amount(tx)
            div_gross += tx.total_amount
            div_net += tx.total_amount - t
        if tx.transaction_type == TransactionType.INTEREST:
            t = tax_amount(tx)
            interest_gross += tx.total_amount

    s2025_stock = summarize(sells_2025, stock_only=True)
    s2025_all = summarize(sells_2025, stock_only=False)
    stock_pos_only = sum(
        (s["pnl_pretax"] for s in sells_2025 if s["class"] == "STOCK" and s["pnl_pretax"] > 0),
        Decimal("0"),
    ).quantize(Decimal("0.01"))

    deriv = [s for s in sells_2025 if s["class"] == "DERIVATIVE"]
    funds = [s for s in sells_2025 if s["class"] == "FUND"]
    deriv_net = sum((s["pnl_pretax"] for s in deriv), Decimal("0")).quantize(Decimal("0.01"))
    fund_net = sum((s["pnl_pretax"] for s in funds), Decimal("0")).quantize(Decimal("0.01"))

    kapital = (s2025_stock["net_pretax"] + div_gross + interest_gross).quantize(Decimal("0.01"))

    print("=" * 62)
    print("2025 日历年度 FIFO 重算（对照 TR 税单）")
    print("=" * 62)
    print(f"TR 税单: 股票卖出盈利 = 1506.05 | Kapitalerträge = 1733.98")
    print()
    print("[仅 STOCK 卖出]")
    print(f"  净盈亏(税前):     {s2025_stock['net_pretax']:>10} EUR")
    print(f"  净盈亏(税后):     {s2025_stock['net_after_tax']:>10} EUR")
    print(f"  盈利单合计(税前): {stock_pos_only:>10} EUR  ← 所有赚钱的股票卖单相加")
    print(f"  盈利单合计:       {s2025_stock['gross_wins_pretax']:>10} EUR")
    print(f"  亏损单合计:       {s2025_stock['gross_losses_pretax']:>10} EUR")
    print(f"  卖出笔数:         {s2025_stock['count']:>10}")
    print()
    print(f"[衍生品卖出] 笔数 {len(deriv)}, 净盈亏 {deriv_net} EUR")
    print(f"[基金/ETF卖出] 笔数 {len(funds)}, 净盈亏 {fund_net} EUR")
    print()
    print(f"[2025 分红] 毛 {div_gross.quantize(Decimal('0.01'))} | 净 {div_net.quantize(Decimal('0.01'))} EUR")
    print(f"[估算 Kapitalerträge] 股票净+分红毛+利息 = {kapital} EUR  (税单 1733.98)")
    print()
    print("[2025 全部卖出含衍生品/ETF]")
    print(f"  净盈亏(税前): {s2025_all['net_pretax']} EUR")

    print()
    print("=" * 62)
    print("对照 TR App")
    print("=" * 62)
    s_all = summarize(sells_all, stock_only=False)
    s_1y = summarize(sells_1y, stock_only=False)
    print(f"全部历史 已实现(税前 FIFO): {s_all['net_pretax']} EUR")
    print(f"过去1年  已实现(税前 FIFO): {s_1y['net_pretax']} EUR")
    print("TR App Max ≈ 45252 | 1Y ≈ 48202 (含大量未实现浮盈，见 API)")

    print()
    print("--- 2025 主要股票卖单 (|pnl|>=100) ---")
    for s in sorted(
        [x for x in sells_2025 if x["class"] == "STOCK" and abs(x["pnl_pretax"]) >= 100],
        key=lambda x: x["pnl_pretax"],
        reverse=True,
    ):
        print(f"  {s['date']}  {s['symbol']:14}  {s['pnl_pretax']:>9}  {s['name'][:36]}")


if __name__ == "__main__":
    asyncio.run(main())
