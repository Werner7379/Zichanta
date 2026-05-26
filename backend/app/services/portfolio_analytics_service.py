"""Trade Republic 按公司（标的）盈亏分析。"""



import asyncio
from dataclasses import dataclass

import logging

from datetime import date, datetime, timezone

from decimal import Decimal

import re

from typing import Dict, List, Optional, Tuple



from sqlalchemy import func, select

from sqlalchemy.ext.asyncio import AsyncSession



from app.models import AssetSource, AssetType, NormalizedAsset, PortfolioPosition, PortfolioTransaction, SourceSyncStatus, TransactionType

from app.services.instrument_classifier import InstrumentClassifier
from app.services.market_data_service import MarketDataService, is_derivative_instrument, is_isin
from app.services.portfolio_service import PortfolioService
from app.services.tr_pytr_service import TradeRepublicPytrService
from app.services.settings_service import EffectiveSettings

logger = logging.getLogger(__name__)

# 德国资本利得预扣：25% Abgeltungsteuer + 1.374% Solidaritätszuschlag（= 25% × 5.5%）

_CAPITAL_GAINS_TAX_RATE = Decimal("0.25")

_SOLIDARITY_TAX_RATE_ON_GAIN = Decimal("0.01374")

_SOLIDARITY_ON_CAPITAL_TAX = (
    _SOLIDARITY_TAX_RATE_ON_GAIN / _CAPITAL_GAINS_TAX_RATE
).quantize(Decimal("0.00001"))

_EFFECTIVE_CAPITAL_TAX_RATE = (
    _CAPITAL_GAINS_TAX_RATE + _SOLIDARITY_TAX_RATE_ON_GAIN
).quantize(Decimal("0.00001"))

_TR_ESTIMATED_SELL_FEE = Decimal("1.00")





@dataclass

class _LedgerState:

    name: str = ""

    currency: str = "EUR"

    quantity: Decimal = Decimal("0")

    total_cost: Decimal = Decimal("0")

    total_invested: Decimal = Decimal("0")

    total_proceeds: Decimal = Decimal("0")

    realized_pnl: Decimal = Decimal("0")

    total_taxes_withheld: Decimal = Decimal("0")

    total_capital_gains_tax: Decimal = Decimal("0")

    total_solidarity_tax: Decimal = Decimal("0")

    total_tax_refunds: Decimal = Decimal("0")

    buy_count: int = 0

    sell_count: int = 0

    tx_count: int = 0



    @classmethod
    def opening_snapshot(cls, opening: "_LedgerState") -> "_LedgerState":
        """复制期初持仓数量与成本，重置时段内盈亏计数。"""
        return cls(
            name=opening.name,
            currency=opening.currency,
            quantity=opening.quantity,
            total_cost=opening.total_cost,
        )





class PortfolioAnalyticsService:

    """从 TR 交易历史计算各公司盈亏。"""



    TRADE_TYPES = (

        TransactionType.BUY,

        TransactionType.SELL,

        TransactionType.DIVIDEND,

        TransactionType.TAX_REFUND,

    )



    def __init__(self, db: AsyncSession):

        self.db = db
        self._tx_cache: Dict[tuple[AssetSource, Optional[str]], List[PortfolioTransaction]] = {}
        self._positions_cache: Dict[AssetSource, Dict[str, PortfolioPosition]] = {}
        self._live_snapshot_cache: Optional[Tuple[Dict[str, Decimal], Optional[datetime]]] = None
        self._last_sync_cache: Optional[Optional[datetime]] = None
        self._last_sync_loaded: bool = False
        self._effective_cache: Optional[EffectiveSettings] = None

    async def _effective(self) -> EffectiveSettings:
        if self._effective_cache is None:
            self._effective_cache = await EffectiveSettings.load(self.db)
        return self._effective_cache



    @staticmethod

    def _pct_on_cost(value: Decimal, cost_basis: Decimal) -> Optional[Decimal]:

        if cost_basis <= 0:

            return None

        return ((value / cost_basis) * Decimal("100")).quantize(Decimal("0.01"))



    @staticmethod

    def _set_gain_loss_pcts(

        row: dict,

        base_key: str,

        pnl_value: Decimal,

        denominator: Decimal,

    ) -> None:

        pct = PortfolioAnalyticsService._pct_on_cost(pnl_value, denominator)

        row[f"{base_key}_pct"] = pct

        row[f"{base_key}_gain_pct"] = pct if pnl_value > 0 else None

        row[f"{base_key}_loss_pct"] = (

            abs(pct) if pnl_value < 0 and pct is not None else None

        )



    @staticmethod

    def _attach_pnl_pcts(

        row: dict,

        cost_basis: Decimal,

        unrealized: Decimal,

        net_after_tax: Optional[Decimal] = None,

        *,

        total_invested: Optional[Decimal] = None,

        realized_pnl: Optional[Decimal] = None,

        realized_after_tax: Optional[Decimal] = None,

        quantity_held: Optional[Decimal] = None,

    ) -> None:

        """写入浮盈/浮亏、已实现/总回报比例与预计税后实际盈利比例。"""

        if cost_basis > 0:

            pct = PortfolioAnalyticsService._pct_on_cost(unrealized, cost_basis)

            row["unrealized_pnl_pct"] = pct

            row["unrealized_gain_pct"] = pct if unrealized > 0 else None

            row["unrealized_loss_pct"] = (

                abs(pct) if unrealized < 0 and pct is not None else None

            )

            if net_after_tax is not None:

                row["net_profit_after_tax_pct"] = PortfolioAnalyticsService._pct_on_cost(

                    net_after_tax - cost_basis, cost_basis

                )

            else:

                row["net_profit_after_tax_pct"] = None

        else:

            row["unrealized_pnl_pct"] = None

            row["unrealized_gain_pct"] = None

            row["unrealized_loss_pct"] = None

            row["net_profit_after_tax_pct"] = None



        if total_invested is not None and total_invested > 0:

            qty = quantity_held if quantity_held is not None else Decimal("0")

            rp = realized_pnl if realized_pnl is not None else Decimal("0")

            rp_at = realized_after_tax if realized_after_tax is not None else Decimal("0")

            PortfolioAnalyticsService._set_gain_loss_pcts(

                row, "realized_pnl", rp, total_invested

            )

            PortfolioAnalyticsService._set_gain_loss_pcts(

                row, "realized_pnl_after_tax", rp_at, total_invested

            )

            if qty <= 0:

                PortfolioAnalyticsService._set_gain_loss_pcts(

                    row, "total_return", rp, total_invested

                )

                PortfolioAnalyticsService._set_gain_loss_pcts(

                    row, "total_return_after_tax", rp_at, total_invested

                )

            else:

                total_pre_tax = (rp + unrealized).quantize(Decimal("0.01"))

                total_after_tax = (rp_at + unrealized).quantize(Decimal("0.01"))

                PortfolioAnalyticsService._set_gain_loss_pcts(

                    row, "total_return", total_pre_tax, total_invested

                )

                PortfolioAnalyticsService._set_gain_loss_pcts(

                    row, "total_return_after_tax", total_after_tax, total_invested

                )

        else:

            for base in (

                "realized_pnl",

                "realized_pnl_after_tax",

                "total_return",

                "total_return_after_tax",

            ):

                row[f"{base}_pct"] = None

                row[f"{base}_gain_pct"] = None

                row[f"{base}_loss_pct"] = None



    @staticmethod

    def _reattach_summary_pcts(item: dict) -> None:

        """根据 summary 行内的金额字段重新写入各类盈利率。"""

        total_invested = item.get("total_invested") or Decimal("0")

        if total_invested <= 0:

            return

        qty = item.get("quantity_held") or Decimal("0")

        avg_cost = item.get("avg_cost") or Decimal("0")

        cost_basis = (qty * avg_cost).quantize(Decimal("0.01")) if qty > 0 else Decimal("0")

        unrealized = item.get("unrealized_pnl") or Decimal("0")

        net_proceeds = None

        if qty > 0:

            mv = item.get("market_value")

            if mv and mv > 0:

                net_proceeds = PortfolioAnalyticsService._net_proceeds_after_liquidation(

                    Decimal(str(mv)).quantize(Decimal("0.01")), unrealized

                )

        PortfolioAnalyticsService._attach_pnl_pcts(

            item,

            cost_basis,

            unrealized,

            net_proceeds,

            total_invested=total_invested,

            realized_pnl=item.get("realized_pnl") or Decimal("0"),

            realized_after_tax=item.get("realized_pnl_after_tax") or Decimal("0"),

            quantity_held=qty,

        )



    @staticmethod

    def _net_proceeds_after_liquidation(

        gross: Decimal,

        unrealized: Decimal,

    ) -> Decimal:

        liq_tax, _, _ = PortfolioAnalyticsService._estimate_liquidation_tax(unrealized)

        return (gross - liq_tax - _TR_ESTIMATED_SELL_FEE).quantize(Decimal("0.01"))



    @staticmethod

    def _split_capital_tax(total_tax: Decimal) -> Tuple[Decimal, Decimal]:

        """将 TR 预扣税费拆分为资本利得税与团结税（团结税 = 盈利 × 1.374%）。"""

        if total_tax <= 0:

            return Decimal("0"), Decimal("0")

        capital = (

            total_tax * _CAPITAL_GAINS_TAX_RATE / _EFFECTIVE_CAPITAL_TAX_RATE

        ).quantize(Decimal("0.01"))

        solidarity = (total_tax - capital).quantize(Decimal("0.01"))

        return capital, solidarity



    @staticmethod

    def _tax_amount(tx: PortfolioTransaction) -> Decimal:

        return (tx.taxes or Decimal("0")).quantize(Decimal("0.01"))



    def _record_withheld_tax(self, state: _LedgerState, taxes: Decimal) -> Tuple[Decimal, Decimal]:

        if taxes <= 0:

            return Decimal("0"), Decimal("0")

        state.total_taxes_withheld += taxes

        capital, solidarity = self._split_capital_tax(taxes)

        state.total_capital_gains_tax += capital

        state.total_solidarity_tax += solidarity

        return capital, solidarity



    async def _load_transactions(

        self,

        source: AssetSource = AssetSource.TRADE_REPUBLIC,

        symbol: Optional[str] = None,

    ) -> List[PortfolioTransaction]:

        cache_key = (source, symbol.upper() if symbol else None)
        if cache_key in self._tx_cache:
            return self._tx_cache[cache_key]

        stmt = (

            select(PortfolioTransaction)

            .where(PortfolioTransaction.source == source)

            .order_by(PortfolioTransaction.executed_at.asc())

        )

        if symbol:

            stmt = stmt.where(PortfolioTransaction.symbol == symbol.upper())

        result = await self.db.execute(stmt)
        rows = list(result.scalars().all())
        self._tx_cache[cache_key] = rows
        return rows



    @staticmethod

    def _as_utc(dt: datetime) -> datetime:

        if dt.tzinfo is None:

            return dt.replace(tzinfo=timezone.utc)

        return dt.astimezone(timezone.utc)



    @staticmethod

    def _filter_transactions_by_date(

        transactions: List[PortfolioTransaction],

        start_date: Optional[datetime] = None,

        end_date: Optional[datetime] = None,

    ) -> List[PortfolioTransaction]:

        if not start_date and not end_date:

            return transactions

        start = PortfolioAnalyticsService._as_utc(start_date) if start_date else None

        end = PortfolioAnalyticsService._as_utc(end_date) if end_date else None

        filtered: List[PortfolioTransaction] = []

        for tx in transactions:

            ts = PortfolioAnalyticsService._as_utc(tx.executed_at)

            if start and ts < start:

                continue

            if end and ts > end:

                continue

            filtered.append(tx)

        return filtered



    @staticmethod

    def _transaction_date_bounds(

        transactions: List[PortfolioTransaction],

    ) -> dict:

        if not transactions:

            return {"min": None, "max": None}

        return {

            "min": transactions[0].executed_at.date().isoformat(),

            "max": transactions[-1].executed_at.date().isoformat(),

        }



    async def get_transaction_date_bounds(

        self,

        source: AssetSource = AssetSource.TRADE_REPUBLIC,

    ) -> dict:

        transactions = await self._load_transactions(source)

        return self._transaction_date_bounds(transactions)



    def _compute_period_ledger_metrics(

        self,

        all_transactions: List[PortfolioTransaction],

        start_date: Optional[datetime] = None,

        end_date: Optional[datetime] = None,

    ) -> Dict[str, dict]:

        """时段内已实现盈亏：期初持仓来自 start 之前的台账，仅累计时段内交易。"""

        start = PortfolioAnalyticsService._as_utc(start_date) if start_date else None

        end = PortfolioAnalyticsService._as_utc(end_date) if end_date else None

        opening: Dict[str, _LedgerState] = {}

        period: Dict[str, _LedgerState] = {}

        period_symbols: set[str] = set()



        for tx in all_transactions:

            if not self._is_tradable(tx):

                continue

            sym = tx.symbol.upper()

            ts = PortfolioAnalyticsService._as_utc(tx.executed_at)

            in_period = (start is None or ts >= start) and (end is None or ts <= end)



            if not in_period:

                if sym not in opening:

                    opening[sym] = _LedgerState(name=tx.name)

                self._apply_transaction(opening[sym], tx, ledger_mode="position_only")

                continue



            period_symbols.add(sym)

            if sym not in period:

                if sym in opening:

                    period[sym] = _LedgerState.opening_snapshot(opening[sym])

                else:

                    period[sym] = _LedgerState(name=tx.name)

            self._apply_transaction(period[sym], tx, ledger_mode="trade_only")



        out: Dict[str, dict] = {}

        for sym in period_symbols:

            state = period[sym]

            realized_pnl = state.realized_pnl.quantize(Decimal("0.01"))

            realized_after_tax = (

                realized_pnl - state.total_taxes_withheld + state.total_tax_refunds

            ).quantize(Decimal("0.01"))

            out[sym] = {

                "transaction_count": state.tx_count,

                "buy_count": state.buy_count,

                "sell_count": state.sell_count,

                "total_invested": state.total_invested.quantize(Decimal("0.01")),

                "total_proceeds": state.total_proceeds.quantize(Decimal("0.01")),

                "realized_pnl": realized_pnl,

                "realized_pnl_after_tax": realized_after_tax,

                "total_taxes_withheld": state.total_taxes_withheld.quantize(Decimal("0.01")),

                "total_capital_gains_tax": state.total_capital_gains_tax.quantize(Decimal("0.01")),

                "total_solidarity_tax": state.total_solidarity_tax.quantize(Decimal("0.01")),

                "total_tax_refunds": state.total_tax_refunds.quantize(Decimal("0.01")),

            }

        return out



    def _build_opening_ledgers(

        self,

        all_transactions: List[PortfolioTransaction],

        start_date: Optional[datetime] = None,

    ) -> Dict[str, _LedgerState]:

        """start 之前的台账状态，用于时段内卖出成本匹配。"""

        start = PortfolioAnalyticsService._as_utc(start_date) if start_date else None

        if start is None:

            return {}

        opening: Dict[str, _LedgerState] = {}

        for tx in all_transactions:

            if not self._is_tradable(tx):

                continue

            ts = PortfolioAnalyticsService._as_utc(tx.executed_at)

            if ts >= start:

                continue

            sym = tx.symbol.upper()

            if sym not in opening:

                opening[sym] = _LedgerState(name=tx.name)

            self._apply_transaction(opening[sym], tx, ledger_mode="position_only")

        return opening



    @staticmethod

    def _period_rank_entries(

        period_map: Dict[str, dict],

        companies: List[dict],

    ) -> tuple[List[dict], List[dict]]:

        """从时段台账构建赢家/输家（仅含该时段有股票买卖的标的）。"""

        by_sym = {c["symbol"]: c for c in companies}

        winners: List[dict] = []

        losers: List[dict] = []

        for sym, pm in period_map.items():

            rp_at = pm["realized_pnl_after_tax"]

            base = by_sym.get(sym, {})

            entry = {

                "symbol": sym,

                "name": base.get("name") or sym,

                "currency": base.get("currency", "EUR"),

                "transaction_count": pm["transaction_count"],

                "buy_count": pm["buy_count"],

                "sell_count": pm["sell_count"],

                "quantity_held": base.get("quantity_held", Decimal("0")),

                "avg_cost": base.get("avg_cost", Decimal("0")),

                "current_price": base.get("current_price"),

                "market_value": base.get("market_value"),

                "total_invested": pm["total_invested"],

                "total_proceeds": pm["total_proceeds"],

                "realized_pnl": pm["realized_pnl"],

                "realized_pnl_after_tax": rp_at,

                "total_taxes_withheld": pm["total_taxes_withheld"],

                "total_capital_gains_tax": pm["total_capital_gains_tax"],

                "total_solidarity_tax": pm["total_solidarity_tax"],

                "total_tax_refunds": pm["total_tax_refunds"],

                "unrealized_pnl": Decimal("0"),

                "total_pnl": rp_at,

            }

            PortfolioAnalyticsService._reattach_summary_pcts(entry)

            if rp_at > 0:

                winners.append(entry)

            elif rp_at < 0:

                losers.append(entry)

        winners.sort(key=lambda x: x["realized_pnl_after_tax"], reverse=True)

        losers.sort(key=lambda x: x["realized_pnl_after_tax"])

        return winners[:5], losers[:5]



    @staticmethod

    def _apply_api_market_to_summary(

        item: dict,

        pos: PortfolioPosition,

        live_mv: Optional[Decimal] = None,

    ) -> None:

        """用 API 同步的市值刷新未实现盈亏（禁止用成本价冒充市价）。"""

        if pos.quantity <= 0:

            item["quantity_held"] = Decimal("0")

            item["unrealized_pnl"] = Decimal("0")

            item["total_pnl"] = (

                item.get("realized_pnl_after_tax", Decimal("0"))

            ).quantize(Decimal("0.01"))

            PortfolioAnalyticsService._reattach_summary_pcts(item)

            return

        item["quantity_held"] = pos.quantity.quantize(Decimal("0.0001"))

        item["avg_cost"] = pos.avg_cost

        item["current_price"] = pos.current_price

        item["name"] = pos.name or item.get("name") or pos.symbol

        mv = live_mv or pos.market_value

        if mv and mv > 0:

            mv = mv.quantize(Decimal("0.01"))

            cost = (pos.quantity * pos.avg_cost).quantize(Decimal("0.01"))

            item["market_value"] = mv

            item["unrealized_pnl"] = (mv - cost).quantize(Decimal("0.01"))

            if pos.quantity > 0:

                item["current_price"] = (mv / pos.quantity).quantize(Decimal("0.0001"))

        item["total_pnl"] = (

            item.get("realized_pnl_after_tax", Decimal("0")) + item.get("unrealized_pnl", Decimal("0"))

        ).quantize(Decimal("0.01"))

        PortfolioAnalyticsService._reattach_summary_pcts(item)



    def _merge_api_holdings_into_summaries(

        self,

        summaries: List[dict],

        positions: Dict[str, PortfolioPosition],

        live_values: Dict[str, Decimal],

    ) -> List[dict]:

        if not positions:

            return summaries

        by_sym = {s["symbol"]: s for s in summaries}

        for sym, pos in positions.items():

            if pos.quantity <= 0:

                if sym in by_sym:

                    self._apply_api_market_to_summary(by_sym[sym], pos, live_values.get(sym))

                continue

            live_mv = live_values.get(sym)

            if sym in by_sym:

                self._apply_api_market_to_summary(by_sym[sym], pos, live_mv)

            else:

                api_rows = self._held_from_api_positions({sym: pos}, live_values)

                if api_rows:

                    summaries.append(api_rows[0])

        summaries.sort(key=lambda x: x["total_pnl"], reverse=True)

        return summaries



    def _apply_period_metrics_to_summaries(

        self,

        summaries: List[dict],

        period_map: Dict[str, dict],

        positions: Dict[str, PortfolioPosition],

    ) -> List[dict]:

        filtered: List[dict] = []

        zero_period = {

            "transaction_count": 0,

            "buy_count": 0,

            "sell_count": 0,

            "total_invested": Decimal("0"),

            "total_proceeds": Decimal("0"),

            "realized_pnl": Decimal("0"),

            "realized_pnl_after_tax": Decimal("0"),

            "total_taxes_withheld": Decimal("0"),

            "total_capital_gains_tax": Decimal("0"),

            "total_solidarity_tax": Decimal("0"),

            "total_tax_refunds": Decimal("0"),

        }

        for item in summaries:

            sym = item["symbol"]

            pm = period_map.get(sym)

            qty = item.get("quantity_held") or Decimal("0")

            is_closed = qty <= 0



            if is_closed:

                lifetime_invested = item.get("total_invested") or Decimal("0")

                lifetime_realized = item.get("realized_pnl") or Decimal("0")

                lifetime_realized_at = item.get("realized_pnl_after_tax") or Decimal("0")

                if pm:

                    merged = {**item, **pm}

                else:

                    merged = {**item, **zero_period}

                merged["total_pnl"] = (

                    lifetime_realized_at + (merged.get("unrealized_pnl") or Decimal("0"))

                ).quantize(Decimal("0.01"))

                PortfolioAnalyticsService._attach_pnl_pcts(

                    merged,

                    Decimal("0"),

                    Decimal("0"),

                    total_invested=lifetime_invested,

                    realized_pnl=lifetime_realized,

                    realized_after_tax=lifetime_realized_at,

                    quantity_held=Decimal("0"),

                )

                filtered.append(merged)

                continue



            if pm:

                merged = {**item, **pm}

            else:

                merged = {**item, **zero_period}

            unrealized = merged["unrealized_pnl"]

            merged["total_pnl"] = (

                merged["realized_pnl_after_tax"] + unrealized

            ).quantize(Decimal("0.01"))

            PortfolioAnalyticsService._reattach_summary_pcts(merged)

            filtered.append(merged)

        filtered.sort(key=lambda x: x["total_pnl"], reverse=True)

        return filtered



    async def _load_positions(

        self,

        source: AssetSource = AssetSource.TRADE_REPUBLIC,

    ) -> Dict[str, PortfolioPosition]:

        if source in self._positions_cache:
            return self._positions_cache[source]

        result = await self.db.execute(

            select(PortfolioPosition).where(PortfolioPosition.source == source)

        )

        rows = {p.symbol: p for p in result.scalars().all()}
        self._positions_cache[source] = rows
        return rows



    @staticmethod
    def _is_tradable(tx: PortfolioTransaction) -> bool:

        if tx.transaction_type not in PortfolioAnalyticsService.TRADE_TYPES:

            return False

        sym = (tx.symbol or "").strip().upper()

        if tx.transaction_type == TransactionType.TAX_REFUND:
            return bool(re.fullmatch(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$", sym))

        if not sym or sym in {"CASH", "UNKNOWN", "EUR", "USD", "TAXOPT", "CASH_EUR"}:
            return False

        if len(sym) < 4:

            return False

        return True



    def _apply_transaction(
        self,
        state: _LedgerState,
        tx: PortfolioTransaction,
        *,
        ledger_mode: str = "full",
    ) -> Decimal:
        """应用单笔交易。ledger_mode: full | trade_only | position_only"""

        pnl_impact = Decimal("0")

        if ledger_mode == "trade_only" and tx.transaction_type == TransactionType.DIVIDEND:
            return Decimal("0")

        if ledger_mode == "position_only" and tx.transaction_type in (
            TransactionType.DIVIDEND,
            TransactionType.TAX_REFUND,
        ):
            return Decimal("0")

        if ledger_mode != "position_only":
            state.tx_count += 1

        state.name = tx.name or state.name
        state.currency = tx.currency

        if tx.transaction_type == TransactionType.BUY:
            state.buy_count += 1
            cost = tx.total_amount + tx.fees
            state.quantity += tx.quantity
            state.total_cost += cost
            state.total_invested += cost
            return pnl_impact

        if tx.transaction_type == TransactionType.SELL:
            state.sell_count += 1
            proceeds = tx.total_amount - tx.fees
            state.total_proceeds += proceeds
            taxes = self._tax_amount(tx)
            if ledger_mode != "position_only":
                self._record_withheld_tax(state, taxes)
            if state.quantity > 0:
                avg = state.total_cost / state.quantity
                cost_basis = (avg * tx.quantity).quantize(Decimal("0.01"))
                if ledger_mode != "position_only":
                    pnl_impact = (proceeds - cost_basis).quantize(Decimal("0.01"))
                    state.realized_pnl += pnl_impact
                state.quantity = max(Decimal("0"), state.quantity - tx.quantity)
                state.total_cost = max(Decimal("0"), state.total_cost - cost_basis)
            return pnl_impact

        if tx.transaction_type == TransactionType.DIVIDEND:
            pnl_impact = tx.total_amount.quantize(Decimal("0.01"))
            state.realized_pnl += pnl_impact
            taxes = self._tax_amount(tx)
            self._record_withheld_tax(state, taxes)
            return pnl_impact

        if tx.transaction_type == TransactionType.TAX_REFUND:
            refund = tx.total_amount.quantize(Decimal("0.01"))
            state.total_tax_refunds += refund
            return refund

        return pnl_impact



    def _summary_from_state(self, symbol: str, state: _LedgerState, positions: Dict[str, PortfolioPosition]) -> dict:

        pos = positions.get(symbol)

        quantity_held = state.quantity

        avg_cost = (

            (state.total_cost / quantity_held).quantize(Decimal("0.0001"))

            if quantity_held > 0

            else Decimal("0")

        )

        # API 持仓快照优先于交易台账（台账可能因卖出/权证未正确解析而残留）
        if positions:
            if pos and pos.quantity > 0:
                quantity_held = pos.quantity
                avg_cost = pos.avg_cost
            else:
                quantity_held = Decimal("0")
                avg_cost = Decimal("0")

        current_price = pos.current_price if pos else None

        market_value = pos.market_value if pos else None

        if market_value is None and pos and current_price:

            market_value = (pos.quantity * current_price).quantize(Decimal("0.01"))



        unrealized = Decimal("0")

        cost_basis = Decimal("0")

        if quantity_held > 0:

            cost_basis = (quantity_held * avg_cost).quantize(Decimal("0.01"))

            if market_value and market_value > 0:

                mv = market_value.quantize(Decimal("0.01"))

                unrealized = (mv - cost_basis).quantize(Decimal("0.01"))

            elif current_price and current_price > 0:

                mv = (quantity_held * current_price).quantize(Decimal("0.01"))

                market_value = mv

                unrealized = (mv - cost_basis).quantize(Decimal("0.01"))



        net_proceeds = None

        if quantity_held > 0 and market_value and market_value > 0:

            net_proceeds = PortfolioAnalyticsService._net_proceeds_after_liquidation(

                market_value.quantize(Decimal("0.01")), unrealized

            )



        realized_pnl = state.realized_pnl.quantize(Decimal("0.01"))

        realized_after_tax = (

            realized_pnl - state.total_taxes_withheld + state.total_tax_refunds

        ).quantize(Decimal("0.01"))

        total_pnl = (realized_after_tax + unrealized).quantize(Decimal("0.01"))



        result = {

            "symbol": symbol,

            "name": state.name or symbol,

            "currency": state.currency,

            "transaction_count": state.tx_count,

            "buy_count": state.buy_count,

            "sell_count": state.sell_count,

            "quantity_held": quantity_held.quantize(Decimal("0.0001")),

            "avg_cost": avg_cost,

            "current_price": current_price,

            "market_value": market_value,

            "total_invested": state.total_invested.quantize(Decimal("0.01")),

            "total_proceeds": state.total_proceeds.quantize(Decimal("0.01")),

            "realized_pnl": realized_pnl,

            "realized_pnl_after_tax": realized_after_tax,

            "total_taxes_withheld": state.total_taxes_withheld.quantize(Decimal("0.01")),

            "total_capital_gains_tax": state.total_capital_gains_tax.quantize(Decimal("0.01")),

            "total_solidarity_tax": state.total_solidarity_tax.quantize(Decimal("0.01")),

            "total_tax_refunds": state.total_tax_refunds.quantize(Decimal("0.01")),

            "unrealized_pnl": unrealized,

            "total_pnl": total_pnl,

        }

        total_invested = state.total_invested.quantize(Decimal("0.01"))

        PortfolioAnalyticsService._attach_pnl_pcts(

            result,

            cost_basis,

            unrealized,

            net_proceeds,

            total_invested=total_invested,

            realized_pnl=realized_pnl,

            realized_after_tax=realized_after_tax,

            quantity_held=quantity_held,

        )

        return result



    def _build_transaction_row(

        self,

        tx: PortfolioTransaction,

        pnl_impact: Decimal,

        state: _LedgerState,

    ) -> dict:

        taxes = self._tax_amount(tx)

        capital_tax: Optional[Decimal] = None

        solidarity_tax: Optional[Decimal] = None

        net_pnl_after_tax: Optional[Decimal] = None



        if taxes > 0:

            capital_tax, solidarity_tax = self._split_capital_tax(taxes)



        if tx.transaction_type == TransactionType.SELL and pnl_impact != 0:

            net_pnl_after_tax = (pnl_impact - taxes).quantize(Decimal("0.01"))

        elif tx.transaction_type == TransactionType.DIVIDEND:

            net_pnl_after_tax = (pnl_impact - taxes).quantize(Decimal("0.01"))

        elif tx.transaction_type == TransactionType.TAX_REFUND:

            net_pnl_after_tax = tx.total_amount.quantize(Decimal("0.01"))



        cumulative_after_tax = (

            state.realized_pnl - state.total_taxes_withheld + state.total_tax_refunds

        ).quantize(Decimal("0.01"))



        return {

            "id": tx.id,

            "executed_at": tx.executed_at,

            "transaction_type": tx.transaction_type,

            "quantity": tx.quantity,

            "price": tx.price,

            "total_amount": tx.total_amount,

            "currency": tx.currency,

            "fees": tx.fees,

            "taxes": taxes if taxes > 0 else None,

            "capital_gains_tax": capital_tax if capital_tax and capital_tax > 0 else None,

            "solidarity_tax": solidarity_tax if solidarity_tax and solidarity_tax > 0 else None,

            "pnl_impact": pnl_impact if pnl_impact != 0 else None,

            "net_pnl_after_tax": net_pnl_after_tax,

            "cumulative_realized_pnl": state.realized_pnl.quantize(Decimal("0.01")),

            "cumulative_realized_pnl_after_tax": cumulative_after_tax,

            "quantity_after": state.quantity.quantize(Decimal("0.0001")),

        }



    async def get_companies_summary(

        self,

        source: AssetSource = AssetSource.TRADE_REPUBLIC,

        start_date: Optional[datetime] = None,

        end_date: Optional[datetime] = None,

    ) -> List[dict]:

        all_transactions = await self._load_transactions(source)

        positions = await self._load_positions(source)

        ledgers: Dict[str, _LedgerState] = {}



        for tx in all_transactions:

            if not self._is_tradable(tx):

                continue

            sym = tx.symbol.upper()

            if sym not in ledgers:

                ledgers[sym] = _LedgerState(name=tx.name)

            self._apply_transaction(ledgers[sym], tx)



        if not ledgers and positions:

            summaries = []

        else:

            summaries = [

                self._summary_from_state(symbol, state, positions)

                for symbol, state in ledgers.items()

            ]



        if start_date or end_date:

            period_map = self._compute_period_ledger_metrics(

                all_transactions, start_date, end_date

            )

            summaries = self._apply_period_metrics_to_summaries(

                summaries, period_map, positions

            )

        else:

            summaries.sort(key=lambda x: x["total_pnl"], reverse=True)



        live_values, _ = await self._load_tr_live_snapshot()

        summaries = self._merge_api_holdings_into_summaries(

            summaries, positions, live_values

        )

        from app.services.market_data_service import MarketDataService, is_isin

        effective = await self._effective()
        market = MarketDataService(self.db, effective)
        ticker_cache = await market._load_ticker_cache()
        asset_class_map = await self._build_asset_class_map(all_transactions)
        pytr = TradeRepublicPytrService(effective)
        need_tr_quote: List[str] = []

        for row in summaries:
            sym = row["symbol"]
            cls = asset_class_map.get(
                sym, self._infer_asset_class(row.get("name"), None)
            )
            if is_isin(sym):
                row["ticker"] = ticker_cache.get(sym)
            else:
                row["ticker"] = sym
            if cls != "DERIVATIVE":
                continue
            qty = row.get("quantity_held") or Decimal("0")
            if qty > 0 and not row.get("current_price"):
                need_tr_quote.append(sym)

        if need_tr_quote:
            row_by_sym = {r["symbol"]: r for r in summaries}
            tr_quotes = await pytr.fetch_ticker_quotes_batch(need_tr_quote)
            for sym in need_tr_quote:
                quote = tr_quotes.get(sym)
                if not quote:
                    continue
                row = row_by_sym.get(sym)
                if not row:
                    continue
                raw = (
                    quote.get("ask_price")
                    or quote.get("last_price")
                    or quote.get("bid_price")
                )
                if raw is None:
                    continue
                cp = Decimal(str(raw))
                row["current_price"] = cp
                qty = row["quantity_held"]
                cost = (qty * row["avg_cost"]).quantize(Decimal("0.01"))
                mv = (qty * cp).quantize(Decimal("0.01"))
                row["market_value"] = mv
                row["unrealized_pnl"] = (mv - cost).quantize(Decimal("0.01"))
                row["total_pnl"] = (
                    row.get("realized_pnl_after_tax", Decimal("0")) + row["unrealized_pnl"]
                ).quantize(Decimal("0.01"))
                PortfolioAnalyticsService._reattach_summary_pcts(row)

        return summaries



    async def _transactions_from_tr_api(
        self,
        sym: str,
        source: AssetSource = AssetSource.TRADE_REPUBLIC,
    ) -> List[PortfolioTransaction]:
        """本地无记录时，从 TR timeline API 拉取单个 ISIN 交易。"""
        effective = await self._effective()
        pytr = TradeRepublicPytrService(effective)
        if not pytr.configured:
            return []
        try:
            rows = await pytr.fetch_transaction_rows_for_isin(sym)
        except Exception as exc:
            logger.warning("TR API 拉取 %s 交易失败: %s", sym, exc)
            return []
        if not rows:
            return []
        ps = PortfolioService(self.db)
        txs: List[PortfolioTransaction] = []
        for row in rows:
            parsed = ps._parse_transaction_row(row)
            if not parsed:
                continue
            tx = PortfolioTransaction(source=source, **parsed)
            if not self._is_tradable(tx):
                continue
            txs.append(tx)
        txs.sort(key=lambda t: t.executed_at)
        return txs



    async def get_company_detail(

        self,

        symbol: str,

        source: AssetSource = AssetSource.TRADE_REPUBLIC,

        start_date: Optional[datetime] = None,

        end_date: Optional[datetime] = None,

    ) -> Optional[dict]:

        sym = symbol.upper()

        positions = await self._load_positions(source)
        all_transactions = await self._load_transactions(source, sym)

        tradable = [tx for tx in all_transactions if self._is_tradable(tx)]

        tr_api_used = False
        if not tradable and is_isin(sym):
            tradable = await self._transactions_from_tr_api(sym, source)
            tr_api_used = bool(tradable)

        if not tradable:
            pos = positions.get(sym)
            if pos and pos.quantity > 0:
                live_values, _ = await self._load_tr_live_snapshot()
                api_rows = self._held_from_api_positions({sym: pos}, live_values)
                if api_rows:
                    effective = await self._effective()
                    pytr = TradeRepublicPytrService(effective)
                    quote = await pytr.fetch_ticker_quote(sym)
                    ask_price = quote.get("ask_price") if quote else None
                    bid_price = quote.get("bid_price") if quote else None
                    quote_exchange = quote.get("exchange") if quote else None
                    return {
                        "summary": api_rows[0],
                        "transactions": [],
                        "position": pos,
                        "ask_price": ask_price,
                        "bid_price": bid_price,
                        "quote_exchange": quote_exchange,
                        "pe_ratio": None,
                        "forward_pe": None,
                        "pe_error": None,
                        "tr_api_transactions": False,
                        "position_only": True,
                    }
            return None



        period_tradable = self._filter_transactions_by_date(

            tradable, start_date, end_date

        )

        if start_date or end_date:

            if not period_tradable:

                return None

            display_txs = period_tradable

        else:

            display_txs = tradable



        start = PortfolioAnalyticsService._as_utc(start_date) if start_date else None

        has_period = start_date is not None or end_date is not None

        if has_period and start is not None:

            opening = _LedgerState(name=tradable[0].name)

            for tx in tradable:

                ts = PortfolioAnalyticsService._as_utc(tx.executed_at)

                if ts >= start:

                    continue

                self._apply_transaction(opening, tx, ledger_mode="position_only")

            state = (

                _LedgerState.opening_snapshot(opening)

                if opening.quantity > 0 or opening.total_cost > 0

                else _LedgerState(name=tradable[0].name)

            )

        else:

            state = _LedgerState(name=tradable[0].name)

        rows: List[dict] = []



        for tx in display_txs:

            mode = "trade_only" if has_period else "full"

            pnl_impact = self._apply_transaction(state, tx, ledger_mode=mode)

            rows.append(self._build_transaction_row(tx, pnl_impact, state))



        rows.reverse()

        # 详情页只需要单个标的，避免再次全量计算整个 companies_summary。
        summary = self._summary_from_state(sym, state, positions)
        if tr_api_used:
            summary["transaction_count"] = len(tradable)



        ask_price = None
        bid_price = None
        quote_exchange = None
        pe_ratio = None
        forward_pe = None
        pe_error = None
        effective = await self._effective()
        pytr = TradeRepublicPytrService(effective)
        quote, pe_data = await asyncio.gather(
            pytr.fetch_ticker_quote(sym),
            pytr.fetch_stock_details(sym),
        )
        if quote:
            ask_price = quote.get("ask_price")
            bid_price = quote.get("bid_price")
            quote_exchange = quote.get("exchange")

        pe_ratio = pe_data.get("pe_ratio")
        forward_pe = pe_data.get("forward_pe")
        pe_error = pe_data.get("error")

        return {
            "summary": summary,
            "transactions": rows,
            "position": positions.get(sym),
            "ask_price": ask_price,
            "bid_price": bid_price,
            "quote_exchange": quote_exchange,
            "pe_ratio": pe_ratio,
            "forward_pe": forward_pe,
            "pe_error": pe_error,
            "tr_api_transactions": tr_api_used,
        }



    @staticmethod

    def _infer_asset_class(name: str, metadata: Optional[dict]) -> str:
        explicit = None
        if metadata and metadata.get("asset_class"):
            explicit = str(metadata["asset_class"]).upper()
        return InstrumentClassifier.classify(
            symbol=None,
            name=name,
            asset_class=explicit,
        ).value

    @staticmethod
    def _is_common_stock(asset_class: str) -> bool:
        """卖飞/逃顶榜仅统计正股（STOCK），排除 ETF、衍生品、Factor 等。"""
        return (asset_class or "").upper().strip() == "STOCK"



    @staticmethod

    def _estimate_liquidation_tax(unrealized_gain: Decimal) -> Tuple[Decimal, Decimal, Decimal]:

        if unrealized_gain <= 0:

            return Decimal("0"), Decimal("0"), Decimal("0")

        capital = (unrealized_gain * _CAPITAL_GAINS_TAX_RATE).quantize(Decimal("0.01"))

        solidarity = (unrealized_gain * _SOLIDARITY_TAX_RATE_ON_GAIN).quantize(Decimal("0.01"))

        total_tax = (capital + solidarity).quantize(Decimal("0.01"))

        return total_tax, capital, solidarity



    async def _load_tr_cash_balance(self) -> Decimal:

        stmt = (

            select(NormalizedAsset)

            .where(

                NormalizedAsset.source == AssetSource.TRADE_REPUBLIC,

                NormalizedAsset.asset_type == AssetType.CASH,

            )

            .order_by(NormalizedAsset.recorded_at.desc())

            .limit(1)

        )

        result = await self.db.execute(stmt)

        row = result.scalar_one_or_none()

        return row.value if row else Decimal("0")



    async def _load_tr_live_snapshot(self) -> Tuple[Dict[str, Decimal], Optional[datetime]]:
        if self._live_snapshot_cache is not None:
            return self._live_snapshot_cache

        max_at = (

            await self.db.execute(

                select(func.max(NormalizedAsset.recorded_at)).where(

                    NormalizedAsset.source == AssetSource.TRADE_REPUBLIC,

                )

            )

        ).scalar_one_or_none()

        if not max_at:
            self._live_snapshot_cache = ({}, None)
            return self._live_snapshot_cache

        result = await self.db.execute(

            select(NormalizedAsset).where(

                NormalizedAsset.source == AssetSource.TRADE_REPUBLIC,

                NormalizedAsset.recorded_at == max_at,

                NormalizedAsset.asset_type != AssetType.CASH,

            )

        )

        mapping = {

            (row.symbol or "").upper(): row.value

            for row in result.scalars().all()

            if row.symbol

        }

        self._live_snapshot_cache = (mapping, max_at)
        return self._live_snapshot_cache



    async def _load_tr_last_sync(self) -> Optional[datetime]:
        if self._last_sync_loaded:
            return self._last_sync_cache

        row = (

            await self.db.execute(

                select(SourceSyncStatus).where(

                    SourceSyncStatus.source == AssetSource.TRADE_REPUBLIC,

                )

            )

        ).scalar_one_or_none()

        self._last_sync_loaded = True
        self._last_sync_cache = row.last_success_at if row else None
        return self._last_sync_cache



    async def _build_asset_class_map(self, transactions: List[PortfolioTransaction]) -> Dict[str, str]:

        mapping: Dict[str, str] = {}

        for tx in transactions:

            if tx.transaction_type not in {TransactionType.BUY, TransactionType.SELL, TransactionType.DIVIDEND}:

                continue

            sym = (tx.symbol or "").upper()

            if not sym or sym == "CASH_EUR":

                continue

            meta = tx.metadata_json or {}

            cls = self._infer_asset_class(tx.name, meta)

            mapping[sym] = cls

        return mapping



    @staticmethod

    def _held_from_api_positions(

        positions: Dict[str, PortfolioPosition],

        live_values: Dict[str, Decimal],

    ) -> List[dict]:

        """无交易历史时，用 API 同步的持仓快照构建分析项。"""

        rows: List[dict] = []

        for sym, pos in positions.items():

            if pos.quantity <= 0:

                continue

            mv = live_values.get(sym) or pos.market_value or (pos.quantity * pos.avg_cost)

            mv = mv.quantize(Decimal("0.01"))

            cost_basis = (pos.quantity * pos.avg_cost).quantize(Decimal("0.01"))

            unrealized = (mv - cost_basis).quantize(Decimal("0.01"))

            net_proceeds = PortfolioAnalyticsService._net_proceeds_after_liquidation(

                mv, unrealized

            )

            item = {

                    "symbol": sym,

                    "name": pos.name,

                    "currency": pos.currency,

                    "transaction_count": 0,

                    "buy_count": 0,

                    "sell_count": 0,

                    "quantity_held": pos.quantity.quantize(Decimal("0.0001")),

                    "avg_cost": pos.avg_cost,

                    "current_price": pos.current_price,

                    "market_value": mv,

                    "total_invested": cost_basis,

                    "total_proceeds": Decimal("0"),

                    "realized_pnl": Decimal("0"),

                    "realized_pnl_after_tax": Decimal("0"),

                    "total_taxes_withheld": Decimal("0"),

                    "total_capital_gains_tax": Decimal("0"),

                    "total_solidarity_tax": Decimal("0"),

                    "total_tax_refunds": Decimal("0"),

                    "unrealized_pnl": unrealized,

                    "total_pnl": unrealized,

                }

            PortfolioAnalyticsService._attach_pnl_pcts(

                item, cost_basis, unrealized, net_proceeds

            )

            rows.append(item)

        return rows



    @staticmethod

    def _enrich_held_from_ledger(held: List[dict], companies: List[dict]) -> List[dict]:

        """把 API 持仓与交易台账的盈亏/税务字段合并。"""

        ledger_map = {c["symbol"]: c for c in companies}

        ledger_keys = (

            "transaction_count",

            "buy_count",

            "sell_count",

            "total_invested",

            "total_proceeds",

            "realized_pnl",

            "realized_pnl_after_tax",

            "total_taxes_withheld",

            "total_capital_gains_tax",

            "total_solidarity_tax",

            "total_tax_refunds",

            "unrealized_pnl_pct",

            "unrealized_gain_pct",

            "unrealized_loss_pct",

            "net_profit_after_tax_pct",

            "realized_pnl_pct",

            "realized_pnl_gain_pct",

            "realized_pnl_loss_pct",

            "realized_pnl_after_tax_pct",

            "realized_pnl_after_tax_gain_pct",

            "realized_pnl_after_tax_loss_pct",

            "total_return_pct",

            "total_return_gain_pct",

            "total_return_loss_pct",

            "total_return_after_tax_pct",

            "total_return_after_tax_gain_pct",

            "total_return_after_tax_loss_pct",

        )

        for item in held:

            leg = ledger_map.get(item["symbol"])

            if not leg:

                continue

            for key in ledger_keys:

                if key in leg:

                    item[key] = leg[key]

            if leg.get("name"):

                item["name"] = leg["name"]

        return held



    async def get_portfolio_overview(

        self,

        source: AssetSource = AssetSource.TRADE_REPUBLIC,

        start_date: Optional[datetime] = None,

        end_date: Optional[datetime] = None,

    ) -> dict:

        """TR 组合级投资分析：持仓、清仓税后测算、现金流、费用与月度盈亏。"""

        all_transactions = await self._load_transactions(source)

        date_bounds = self._transaction_date_bounds(all_transactions)

        period_txs = self._filter_transactions_by_date(

            all_transactions, start_date, end_date

        )

        has_period_filter = start_date is not None or end_date is not None

        transactions = period_txs if has_period_filter else all_transactions

        positions = await self._load_positions(source)

        companies = await self.get_companies_summary(

            source, start_date=start_date, end_date=end_date

        )

        asset_class_map = await self._build_asset_class_map(transactions)

        cash_balance = await self._load_tr_cash_balance()

        live_values, live_snapshot_at = await self._load_tr_live_snapshot()

        last_sync_at = await self._load_tr_last_sync()

        effective = await self._effective()

        pytr = TradeRepublicPytrService(effective)



        if positions:

            held = self._held_from_api_positions(positions, live_values)

            held = self._enrich_held_from_ledger(held, companies)

        else:

            held = [c for c in companies if c["quantity_held"] > 0]

        quote_cache: Dict[str, Optional[Decimal]] = {}

        held_isins = [item["symbol"] for item in held]

        tr_quotes = await pytr.fetch_ticker_quotes_batch(held_isins)

        for item in held:

            sym = item["symbol"]

            quote = tr_quotes.get(sym)

            if quote and quote.get("ask_price") is not None:

                quote_cache[sym] = quote["ask_price"]

            elif quote and quote.get("last_price") is not None:

                quote_cache[sym] = quote["last_price"]

            else:

                quote_cache[sym] = item.get("current_price")



        position_rows: List[dict] = []

        total_market = Decimal("0")

        total_cost_basis = Decimal("0")

        total_unrealized = Decimal("0")

        total_liquidation_tax = Decimal("0")

        total_liquidation_capital_tax = Decimal("0")

        total_liquidation_solidarity_tax = Decimal("0")

        total_liquidation_fees = Decimal("0")

        total_gross_proceeds = Decimal("0")

        total_net_after_tax = Decimal("0")



        for item in held:

            sym = item["symbol"]

            qty = item["quantity_held"]

            avg_cost = item["avg_cost"]

            cost_basis = (avg_cost * qty).quantize(Decimal("0.01"))

            price = quote_cache.get(sym) or item.get("current_price") or avg_cost

            live_mv = live_values.get(sym)

            if live_mv is not None and live_mv > 0:

                gross = live_mv.quantize(Decimal("0.01"))

                if qty > 0:

                    price = (gross / qty).quantize(Decimal("0.0001"))

            else:

                gross = (qty * price).quantize(Decimal("0.01"))

            unrealized = (gross - cost_basis).quantize(Decimal("0.01"))

            liq_tax, cap_tax, sol_tax = self._estimate_liquidation_tax(unrealized)

            sell_fee = _TR_ESTIMATED_SELL_FEE

            net = (gross - liq_tax - sell_fee).quantize(Decimal("0.01"))

            asset_class = asset_class_map.get(sym, self._infer_asset_class(item["name"], None))



            total_market += gross

            total_cost_basis += cost_basis

            total_unrealized += unrealized

            total_liquidation_tax += liq_tax

            total_liquidation_capital_tax += cap_tax

            total_liquidation_solidarity_tax += sol_tax

            total_liquidation_fees += sell_fee

            total_gross_proceeds += gross

            total_net_after_tax += net



            position_rows.append(

                {

                    **item,

                    "current_price": price,

                    "market_value": gross,

                    "cost_basis": cost_basis,

                    "unrealized_pnl": unrealized,

                    "unrealized_pnl_after_tax": (unrealized - liq_tax).quantize(Decimal("0.01")),

                    "liquidation_estimated_tax": liq_tax,

                    "liquidation_capital_tax": cap_tax,

                    "liquidation_solidarity_tax": sol_tax,

                    "liquidation_sell_fee": sell_fee,

                    "liquidation_net_proceeds": net,

                    "asset_class": asset_class,

                    "weight_pct": Decimal("0"),

                }

            )

            PortfolioAnalyticsService._attach_pnl_pcts(

                position_rows[-1],

                cost_basis,

                unrealized,

                net,

                total_invested=position_rows[-1].get("total_invested", cost_basis),

                realized_pnl=position_rows[-1].get("realized_pnl", Decimal("0")),

                realized_after_tax=position_rows[-1].get(

                    "realized_pnl_after_tax", Decimal("0")

                ),

                quantity_held=qty,

            )



        if total_market > 0:

            for row in position_rows:

                row["weight_pct"] = ((row["market_value"] / total_market) * Decimal("100")).quantize(Decimal("0.01"))



        position_rows.sort(key=lambda x: x["market_value"], reverse=True)



        # 汇总已实现 / 费用 / 分红 / 现金流

        total_fees = Decimal("0")

        total_dividends_gross = Decimal("0")

        total_dividends_net = Decimal("0")

        total_deposits = Decimal("0")

        total_withdrawals = Decimal("0")

        total_interest_gross = Decimal("0")

        total_interest_net = Decimal("0")

        total_taxes_withheld = Decimal("0")

        total_tax_refunds = Decimal("0")

        buy_count = 0

        sell_count = 0



        for tx in transactions:

            if tx.transaction_type in {TransactionType.BUY, TransactionType.SELL}:

                total_fees += tx.fees or Decimal("0")

                if tx.transaction_type == TransactionType.BUY:

                    buy_count += 1

                else:

                    sell_count += 1

            if tx.transaction_type == TransactionType.DIVIDEND:

                total_dividends_gross += tx.total_amount

                tax = self._tax_amount(tx)

                total_taxes_withheld += tax

                total_dividends_net += (tx.total_amount - tax).quantize(Decimal("0.01"))

            if tx.transaction_type == TransactionType.DEPOSIT:

                total_deposits += tx.total_amount

            if tx.transaction_type == TransactionType.WITHDRAWAL:

                total_withdrawals += tx.total_amount

            if tx.transaction_type == TransactionType.INTEREST:

                total_interest_gross += tx.total_amount

                tax = self._tax_amount(tx)

                total_taxes_withheld += tax

                total_interest_net += (tx.total_amount - tax).quantize(Decimal("0.01"))

            if tx.transaction_type == TransactionType.TAX_REFUND:

                total_tax_refunds += tx.total_amount

            if tx.transaction_type == TransactionType.SELL:

                total_taxes_withheld += self._tax_amount(tx)



        net_funding = (total_deposits - total_withdrawals).quantize(Decimal("0.01"))

        period_map: Dict[str, dict] = {}

        if has_period_filter:

            period_map = self._compute_period_ledger_metrics(

                all_transactions, start_date, end_date

            )

            realized_pnl = sum(

                (v["realized_pnl"] for v in period_map.values()), Decimal("0")

            )

            realized_after_tax = sum(

                (v["realized_pnl_after_tax"] for v in period_map.values()), Decimal("0")

            )

        else:

            realized_pnl = sum((c["realized_pnl"] for c in companies), Decimal("0"))

            realized_after_tax = sum(

                (c["realized_pnl_after_tax"] for c in companies), Decimal("0")

            )

        total_unrealized_all = total_unrealized.quantize(Decimal("0.01"))

        portfolio_unrealized_pct = PortfolioAnalyticsService._pct_on_cost(

            total_unrealized_all, total_cost_basis

        )

        portfolio_net_pct = PortfolioAnalyticsService._pct_on_cost(

            total_net_after_tax - total_cost_basis, total_cost_basis

        )

        total_pnl_after_tax = (realized_after_tax + total_unrealized_all - total_liquidation_tax).quantize(Decimal("0.01"))
        expected_total_pnl = (realized_pnl + total_unrealized_all).quantize(Decimal("0.01"))
        expected_total_pnl_after_tax = (realized_after_tax + total_unrealized_all).quantize(Decimal("0.01"))
        total_invested_all = sum((c["total_invested"] for c in companies), Decimal("0"))
        expected_total_pnl_pct = PortfolioAnalyticsService._pct_on_cost(
            expected_total_pnl, total_invested_all
        )



        portfolio_gross = (total_gross_proceeds + cash_balance).quantize(Decimal("0.01"))

        portfolio_net_liquidation = (

            total_net_after_tax + cash_balance

        ).quantize(Decimal("0.01"))



        # 月度盈亏：时段筛选下仅股票买卖（税后）；全历史含分红/利息/退税

        monthly: Dict[str, Decimal] = {}

        ledgers: Dict[str, _LedgerState] = {}

        opening_ledgers = (

            self._build_opening_ledgers(all_transactions, start_date)

            if has_period_filter

            else {}

        )

        for tx in transactions:

            month_key = tx.executed_at.strftime("%Y-%m")

            pnl = Decimal("0")

            if self._is_tradable(tx):

                sym = tx.symbol.upper()

                if sym not in ledgers:

                    if sym in opening_ledgers:

                        ledgers[sym] = _LedgerState.opening_snapshot(opening_ledgers[sym])

                    else:

                        ledgers[sym] = _LedgerState(name=tx.name)

                mode = "trade_only" if has_period_filter else "full"

                pnl = self._apply_transaction(ledgers[sym], tx, ledger_mode=mode)

                if tx.transaction_type == TransactionType.SELL:

                    pnl = (pnl - self._tax_amount(tx)).quantize(Decimal("0.01"))

                elif tx.transaction_type == TransactionType.DIVIDEND and not has_period_filter:

                    pnl = (pnl - self._tax_amount(tx)).quantize(Decimal("0.01"))

                elif tx.transaction_type == TransactionType.TAX_REFUND and has_period_filter:

                    pnl = tx.total_amount.quantize(Decimal("0.01"))

            elif not has_period_filter and tx.transaction_type == TransactionType.TAX_REFUND:

                pnl = tx.total_amount

            elif not has_period_filter and tx.transaction_type == TransactionType.INTEREST:

                pnl = (tx.total_amount - self._tax_amount(tx)).quantize(Decimal("0.01"))

            elif tx.transaction_type == TransactionType.DEPOSIT:

                pnl = Decimal("0")

            elif tx.transaction_type == TransactionType.WITHDRAWAL:

                pnl = Decimal("0")

            if pnl != 0:

                monthly[month_key] = monthly.get(month_key, Decimal("0")) + pnl



        monthly_pnl = [

            {"month": k, "pnl_after_tax": v.quantize(Decimal("0.01"))}

            for k, v in sorted(monthly.items())

        ]



        # 资产类别配置

        class_totals: Dict[str, Decimal] = {}

        for row in position_rows:

            cls = row["asset_class"]

            class_totals[cls] = class_totals.get(cls, Decimal("0")) + row["market_value"]

        asset_class_allocation = [

            {

                "label": k,

                "value": v.quantize(Decimal("0.01")),

                "weight_pct": ((v / total_market) * Decimal("100")).quantize(Decimal("0.01")) if total_market > 0 else Decimal("0"),

            }

            for k, v in sorted(class_totals.items(), key=lambda x: x[1], reverse=True)

        ]



        top_holdings = [

            {

                "label": r["name"],

                "symbol": r["symbol"],

                "name": r["name"],

                "value": r["market_value"],

                "weight_pct": r["weight_pct"],

            }

            for r in position_rows[:10]

        ]



        hhi = Decimal("0")

        if total_market > 0:

            hhi = sum(((r["weight_pct"] / Decimal("100")) ** 2 for r in position_rows), Decimal("0")).quantize(Decimal("0.0001"))



        if has_period_filter:
            winners, losers = self._period_rank_entries(period_map, companies)
        else:
            winners = sorted(
                [c for c in companies if c["total_pnl"] > 0],
                key=lambda x: x["total_pnl"],
                reverse=True,
            )[:5]
            losers = sorted(
                [c for c in companies if c["total_pnl"] < 0],
                key=lambda x: x["total_pnl"],
            )[:5]

        period_total_invested = sum(
            (c["total_invested"] for c in companies), Decimal("0")
        ).quantize(Decimal("0.01"))
        period_total_proceeds = sum(
            (c["total_proceeds"] for c in companies), Decimal("0")
        ).quantize(Decimal("0.01"))
        if has_period_filter:
            period_total_invested = sum(
                (v["total_invested"] for v in period_map.values()), Decimal("0")
            ).quantize(Decimal("0.01"))
            period_total_proceeds = sum(
                (v["total_proceeds"] for v in period_map.values()), Decimal("0")
            ).quantize(Decimal("0.01"))
            traded_count = len(period_map)
            non_stock_refunds = Decimal("0")
            for tx in transactions:
                if tx.transaction_type != TransactionType.TAX_REFUND:
                    continue
                if self._is_tradable(tx):
                    continue
                non_stock_refunds += tx.total_amount
            period_net_pnl = (
                realized_after_tax
                + total_dividends_net
                + total_interest_net
                + non_stock_refunds
            ).quantize(Decimal("0.01"))
        else:
            traded_count = len(companies)
            period_net_pnl = (
                realized_after_tax
                + total_dividends_net
                + total_interest_net
                + total_tax_refunds
            ).quantize(Decimal("0.01"))
        period_roi = (
            (period_net_pnl / net_funding * Decimal("100")).quantize(Decimal("0.01"))
            if net_funding > 0
            else None
        )
        period_effective_tax_rate = None
        if realized_pnl > 0:
            period_effective_tax_rate = (
                total_taxes_withheld / realized_pnl * Decimal("100")
            ).quantize(Decimal("0.01"))

        return {
            "currency": "EUR",
            "last_sync_at": last_sync_at,
            "date_bounds": date_bounds,
            "period": {
                "start": start_date.date().isoformat() if start_date else None,
                "end": end_date.date().isoformat() if end_date else None,
                "filtered": has_period_filter,
                "summary": {
                    "transaction_count": len(transactions),
                    "traded_count": traded_count,
                    "buy_count": buy_count,
                    "sell_count": sell_count,
                    "realized_pnl": realized_pnl,
                    "realized_pnl_after_tax": realized_after_tax,
                    "total_invested": period_total_invested,
                    "total_proceeds": period_total_proceeds,
                    "period_net_pnl": period_net_pnl,
                },
                "cash_flow": {
                    "total_deposits": total_deposits.quantize(Decimal("0.01")),
                    "total_withdrawals": total_withdrawals.quantize(Decimal("0.01")),
                    "net_funding": net_funding,
                    "roi_pct": period_roi,
                    "roi_denominator": (
                        net_funding if net_funding > 0 else period_total_invested
                    ).quantize(Decimal("0.01")),
                },
                "income_costs": {
                    "total_fees": total_fees.quantize(Decimal("0.01")),
                    "total_dividends_gross": total_dividends_gross.quantize(Decimal("0.01")),
                    "total_dividends_net": total_dividends_net.quantize(Decimal("0.01")),
                    "total_interest_gross": total_interest_gross.quantize(Decimal("0.01")),
                    "total_interest_net": total_interest_net.quantize(Decimal("0.01")),
                },
                "tax_summary": {
                    "total_taxes_withheld": total_taxes_withheld.quantize(Decimal("0.01")),
                    "total_tax_refunds": total_tax_refunds.quantize(Decimal("0.01")),
                    "net_tax_paid": (total_taxes_withheld - total_tax_refunds).quantize(Decimal("0.01")),
                    "effective_tax_rate_pct": period_effective_tax_rate,
                    "pending_liquidation_tax": Decimal("0"),
                },
                "monthly_pnl": monthly_pnl,
                "winners": winners,
                "losers": losers,
            },
            "current": {
                "snapshot_at": live_snapshot_at,
                "summary": {
                    "held_count": len(held),
                    "total_market_value": total_market,
                    "total_cost_basis": total_cost_basis,
                    "cash_balance": cash_balance,
                    "total_portfolio_value": (total_market + cash_balance).quantize(Decimal("0.01")),
                    "unrealized_pnl": total_unrealized_all,
                    "realized_pnl": realized_pnl.quantize(Decimal("0.01")),
                    "realized_pnl_after_tax": realized_after_tax.quantize(Decimal("0.01")),
                    "expected_total_pnl": expected_total_pnl,
                    "expected_total_pnl_after_tax": expected_total_pnl_after_tax,
                    "total_pnl_after_tax_estimate": total_pnl_after_tax,
                    "concentration_hhi": hhi,
                    "unrealized_pnl_pct": portfolio_unrealized_pct,
                    "unrealized_gain_pct": portfolio_unrealized_pct
                    if total_unrealized_all > 0
                    else None,
                    "unrealized_loss_pct": abs(portfolio_unrealized_pct)
                    if total_unrealized_all < 0 and portfolio_unrealized_pct is not None
                    else None,
                    "expected_total_pnl_pct": expected_total_pnl_pct,
                    "net_profit_after_tax_pct": portfolio_net_pct,
                },
                "liquidation": {
                    "positions_gross": total_gross_proceeds,
                    "cash_balance": cash_balance,
                    "total_gross": portfolio_gross,
                    "estimated_sell_fees": total_liquidation_fees,
                    "estimated_capital_gains_tax": total_liquidation_capital_tax,
                    "estimated_solidarity_tax": total_liquidation_solidarity_tax,
                    "total_estimated_tax": total_liquidation_tax,
                    "net_after_liquidation": portfolio_net_liquidation,
                    "note": "按德国 25% 资本利得税 + 1.374% 团结税估算未实现盈利预扣；亏损仓位不计税；每笔卖单假设 1 EUR 手续费。",
                },
                "positions": position_rows,
                "asset_class_allocation": asset_class_allocation,
                "top_holdings": top_holdings,
            },
        }


    @staticmethod
    def _sell_unit_price(tx: PortfolioTransaction) -> Decimal:
        if tx.price and tx.price > 0:
            return tx.price
        if tx.quantity and tx.quantity > 0:
            return (tx.total_amount / tx.quantity).quantize(Decimal("0.0001"))
        return Decimal("0")

    async def get_timing_review(
        self,
        source: AssetSource = AssetSource.TRADE_REPUBLIC,
        limit: int = 5,
    ) -> dict:
        """卖飞榜 / 逃顶榜：亏损卖出后反弹 vs 盈利卖出后回落（仅正股 STOCK）。"""
        all_transactions = await self._load_transactions(source)
        tradable = [tx for tx in all_transactions if self._is_tradable(tx)]
        asset_class_map = await self._build_asset_class_map(all_transactions)
        by_sym: Dict[str, List[PortfolioTransaction]] = {}
        for tx in tradable:
            sym = tx.symbol.upper()
            cls = asset_class_map.get(sym, self._infer_asset_class(tx.name, tx.metadata_json))
            if not self._is_common_stock(cls):
                continue
            by_sym.setdefault(sym, []).append(tx)

        summaries = await self.get_companies_summary(source=source)
        summary_by = {s["symbol"]: s for s in summaries}
        positions = await self._load_positions(source)
        effective = await self._effective()
        market = MarketDataService(self.db, effective)
        pytr = TradeRepublicPytrService(effective)
        ticker_cache = await market._load_ticker_cache()

        regret: List[dict] = []
        great: List[dict] = []
        candidates: List[tuple] = []

        for sym, txs in by_sym.items():
            txs.sort(key=lambda t: t.executed_at)
            state = _LedgerState(name=txs[0].name)
            last_loss_sell: Optional[tuple] = None
            last_profit_sell: Optional[tuple] = None

            for tx in txs:
                pnl = self._apply_transaction(state, tx)
                if tx.transaction_type != TransactionType.SELL:
                    continue
                unit = self._sell_unit_price(tx)
                if unit <= 0:
                    continue
                payload = (tx.executed_at, unit, pnl)
                if pnl < 0:
                    last_loss_sell = payload
                elif pnl > 0:
                    last_profit_sell = payload

            if last_loss_sell or last_profit_sell:
                candidates.append((sym, state.name or sym, last_loss_sell, last_profit_sell))

        tr_quotes = await pytr.fetch_ticker_quotes_batch(
            [sym for sym, _, _, _ in candidates]
        )

        async def resolve_current(
            sym: str,
            name: str,
            reference_price: Decimal,
        ) -> tuple[Optional[Decimal], Optional[str]]:
            def sane(price: Decimal) -> bool:
                return MarketDataService._price_ratio_sane(price, reference_price)

            ticker = ticker_cache.get(sym)

            tr_q = tr_quotes.get(sym)
            if tr_q:
                for field in ("last_price", "bid_price", "ask_price"):
                    raw = tr_q.get(field)
                    if raw is not None:
                        cp = Decimal(str(raw))
                        if cp > 0 and sane(cp):
                            return cp, ticker

            summary = summary_by.get(sym)
            if summary and summary.get("current_price"):
                cp = Decimal(str(summary["current_price"]))
                if sane(cp):
                    return cp, ticker or summary.get("ticker")
            pos = positions.get(sym)
            if pos and pos.current_price and pos.current_price > 0 and sane(pos.current_price):
                return pos.current_price, ticker
            try:
                if not ticker:
                    ticker = await market.resolve_yahoo_ticker(
                        sym,
                        name=name,
                        reference_price=reference_price,
                        skip_tr=True,
                    )
                chart = await market.fetch_chart(
                    sym,
                    "1d",
                    name=name,
                    reference_price=reference_price,
                    skip_tr=True,
                    skip_pytr=True,
                    db=self.db,
                    effective_settings=effective,
                )
                cp = chart.get("current_price")
                if cp is not None:
                    cp_dec = Decimal(str(cp))
                    if sane(cp_dec):
                        return cp_dec, ticker
                points = chart.get("points") or []
                if points:
                    cp_dec = Decimal(str(points[-1].get("price")))
                    if sane(cp_dec):
                        return cp_dec, ticker
            except Exception:
                return None, ticker
            return None, ticker

        for sym, name, last_loss_sell, last_profit_sell in candidates:
            ref_prices = [
                payload[1]
                for payload in (last_loss_sell, last_profit_sell)
                if payload
            ]
            if not ref_prices:
                continue
            # 用最低卖出价校验现价，避免误把港股/美股 ADR 价格当成 EUR
            reference_price = min(ref_prices)
            current, ticker = await resolve_current(sym, name, reference_price)
            if not current or current <= 0:
                continue

            if last_loss_sell and current > last_loss_sell[1]:
                sell_at, sell_price, sell_pnl = last_loss_sell
                gap = (current - sell_price).quantize(Decimal("0.0001"))
                gap_pct = (gap / sell_price * Decimal("100")).quantize(Decimal("0.01"))
                regret.append({
                    "symbol": sym,
                    "name": name,
                    "ticker": ticker,
                    "currency": "EUR",
                    "sell_at": sell_at,
                    "sell_price": sell_price.quantize(Decimal("0.0001")),
                    "current_price": current.quantize(Decimal("0.0001")),
                    "sell_pnl": sell_pnl.quantize(Decimal("0.01")),
                    "gap_amount": gap,
                    "gap_pct": gap_pct,
                })

            if last_profit_sell and current < last_profit_sell[1]:
                sell_at, sell_price, sell_pnl = last_profit_sell
                gap = (sell_price - current).quantize(Decimal("0.0001"))
                gap_pct = (gap / sell_price * Decimal("100")).quantize(Decimal("0.01"))
                great.append({
                    "symbol": sym,
                    "name": name,
                    "ticker": ticker,
                    "currency": "EUR",
                    "sell_at": sell_at,
                    "sell_price": sell_price.quantize(Decimal("0.0001")),
                    "current_price": current.quantize(Decimal("0.0001")),
                    "sell_pnl": sell_pnl.quantize(Decimal("0.01")),
                    "gap_amount": gap,
                    "gap_pct": gap_pct,
                })

        regret.sort(key=lambda x: x["gap_pct"], reverse=True)
        great.sort(key=lambda x: x["gap_pct"], reverse=True)

        return {
            "sell_too_early": regret[:limit],
            "sell_well_timed": great[:limit],
        }

