"""看板 — 持仓/Watchlist 报价；正股 Yahoo、衍生品 TR。"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AppSetting, AssetSource, PortfolioPosition, TrPriceSnapshot
from app.services.instrument_classifier import InstrumentClassifier
from app.services.market_facade import MarketFacade
from app.services.market_data_service import (
    MarketDataService,
    is_isin,
)
from app.services.portfolio_analytics_service import PortfolioAnalyticsService
from app.services.settings_service import EffectiveSettings
from app.services.tr_pytr_service import TradeRepublicPytrService

logger = logging.getLogger(__name__)

WATCHLIST_KEY = "tr_watchlist"
SNAPSHOT_MIN_INTERVAL = timedelta(minutes=30)


class TrDashboardService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def _effective(self) -> EffectiveSettings:
        return await EffectiveSettings.load(self.db)

    async def _load_watchlist_raw(self) -> List[dict]:
        row = await self.db.get(AppSetting, WATCHLIST_KEY)
        if not row or not row.value:
            return []
        try:
            data = json.loads(row.value)
            return data if isinstance(data, list) else []
        except json.JSONDecodeError:
            return []

    async def get_watchlist(self) -> List[dict]:
        items = []
        for item in await self._load_watchlist_raw():
            sym = (item.get("symbol") or item.get("isin") or "").upper()
            if not sym:
                continue
            entry: dict = {"symbol": sym, "name": item.get("name") or sym}
            if item.get("kind"):
                entry["kind"] = item["kind"]
            items.append(entry)
        return items

    async def save_watchlist(self, items: List[dict]) -> List[dict]:
        normalized = []
        seen: set[str] = set()
        for item in items:
            sym = (item.get("symbol") or item.get("isin") or "").upper()
            if not sym or sym in seen:
                continue
            seen.add(sym)
            row: dict = {"symbol": sym, "name": item.get("name") or sym}
            if item.get("kind"):
                row["kind"] = item["kind"]
            normalized.append(row)
        payload = json.dumps(normalized, ensure_ascii=False)
        row = await self.db.get(AppSetting, WATCHLIST_KEY)
        if row:
            row.value = payload
        else:
            self.db.add(AppSetting(key=WATCHLIST_KEY, value=payload))
        await self.db.flush()
        return normalized

    async def add_watchlist_item(self, symbol: str, name: Optional[str] = None) -> List[dict]:
        sym = symbol.upper().strip()
        if not sym:
            raise ValueError("股票代码不能为空")

        effective = await self._effective()
        market = MarketDataService(db=self.db, effective=effective)

        if is_isin(sym):
            raise ValueError("Watchlist 请使用股票代码（如 AAOI），不要使用 ISIN")

        validated = await market.validate_ticker(sym)
        if not validated:
            raise ValueError(f"未找到股票代码 {sym}，请检查拼写或尝试搜索")

        display_name = (name or "").strip() or validated["name"]
        items = await self.get_watchlist()
        if not any(i["symbol"] == validated["symbol"] for i in items):
            items.append(
                {
                    "symbol": validated["symbol"],
                    "name": display_name,
                    "kind": "ticker",
                }
            )
        return await self.save_watchlist(items)

    async def remove_watchlist_item(self, symbol: str) -> List[dict]:
        sym = symbol.upper().strip()
        items = [i for i in await self.get_watchlist() if i["symbol"] != sym]
        return await self.save_watchlist(items)

    @staticmethod
    def _quote_from_tr(tr_q: Optional[dict]) -> Optional[dict]:
        if not tr_q:
            return None
        last = tr_q.get("ask_price") or tr_q.get("last_price") or tr_q.get("bid_price")
        if last is None:
            return None
        return {
            "last_price": Decimal(str(last)).quantize(Decimal("0.0001")),
            "ask_price": tr_q.get("ask_price"),
            "bid_price": tr_q.get("bid_price"),
            "currency": "EUR",
        }

    @staticmethod
    def _change_vs_ref(
        current: Optional[Decimal], ref: Optional[Decimal]
    ) -> tuple[Optional[Decimal], Optional[Decimal]]:
        if current is None or ref is None or ref == 0:
            return None, None
        delta = (current - ref).quantize(Decimal("0.01"))
        pct = (delta / ref * Decimal("100")).quantize(Decimal("0.01"))
        return delta, pct

    async def _build_instrument(
        self,
        *,
        symbol: str,
        name: str,
        source: str,
        quote: Optional[dict],
        quantity: Optional[Decimal] = None,
        avg_cost: Optional[Decimal] = None,
        symbol_kind: Optional[str] = None,
        pnl_mode: str = "intraday",
    ) -> dict:
        last = None
        ask = None
        bid = None
        change_amount = None
        change_pct = None

        if quote:
            if quote.get("last_price") is not None:
                last = Decimal(str(quote["last_price"]))
            if quote.get("ask_price") is not None:
                ask = Decimal(str(quote["ask_price"]))
            if quote.get("bid_price") is not None:
                bid = Decimal(str(quote["bid_price"]))

        if pnl_mode == "position" and last is not None and avg_cost is not None and avg_cost > 0:
            change_amount, change_pct = self._change_vs_ref(last, avg_cost)
        elif pnl_mode == "intraday":
            if quote and quote.get("change_pct") is not None:
                change_pct = Decimal(str(quote["change_pct"]))
            if quote and quote.get("change_amount") is not None:
                change_amount = Decimal(str(quote["change_amount"]))

        out: dict = {
            "symbol": symbol.upper(),
            "name": name,
            "source": source,
            "quantity": quantity.quantize(Decimal("0.0001")) if quantity is not None else None,
            "avg_cost": avg_cost.quantize(Decimal("0.0001")) if avg_cost is not None else None,
            "current_price": last,
            "ask_price": ask,
            "bid_price": bid,
            "change_amount": change_amount,
            "change_pct": change_pct,
            "history": [],
        }
        if symbol_kind:
            out["symbol_kind"] = symbol_kind
        return out

    async def get_dashboard(self, history_days: int = 30) -> dict:
        del history_days  # 持仓盈亏率不再用快照历史
        effective = await self._effective()
        market = MarketDataService(db=self.db, effective=effective)
        analytics = PortfolioAnalyticsService(self.db)
        pytr = TradeRepublicPytrService(effective)

        all_txs = await analytics._load_transactions(AssetSource.TRADE_REPUBLIC)
        asset_class_map = await analytics._build_asset_class_map(all_txs)

        pos_stmt = select(PortfolioPosition).where(
            PortfolioPosition.source == AssetSource.TRADE_REPUBLIC,
            PortfolioPosition.quantity > 0,
        )
        positions = list((await self.db.execute(pos_stmt)).scalars().all())
        watchlist = await self.get_watchlist()

        holding_syms = {p.symbol.upper() for p in positions}
        watch_only = [w for w in watchlist if w["symbol"] not in holding_syms]

        targets: List[tuple[str, str, str, Optional[PortfolioPosition], Optional[str]]] = []
        for p in positions:
            targets.append((p.symbol.upper(), p.name or p.symbol, "holding", p, "isin"))
        for w in watch_only:
            targets.append((w["symbol"], w["name"], "watchlist", None, w.get("kind") or "ticker"))

        deriv_syms = [
            sym
            for sym, name, _, _, _ in targets
            if InstrumentClassifier.is_derivative(
                symbol=sym, name=name, asset_class=asset_class_map.get(sym)
            )
        ]
        tr_quotes = await pytr.fetch_ticker_quotes_batch(deriv_syms) if deriv_syms else {}
        quote_cache: dict[str, Optional[dict]] = {}
        facade = MarketFacade(market)

        non_deriv_targets = [
            (sym, name, pos, asset_class_map.get(sym))
            for sym, name, _, pos, _ in targets
            if not InstrumentClassifier.is_derivative(
                symbol=sym, name=name, asset_class=asset_class_map.get(sym)
            )
        ]
        if non_deriv_targets:
            quote_cache.update(
                await facade.get_quotes_batch(
                    [
                        (sym, name, cls, pos.avg_cost if pos else None)
                        for sym, name, pos, cls in non_deriv_targets
                    ]
                )
            )

        holdings_out: List[dict] = []
        watchlist_out: List[dict] = []

        for sym, name, src, pos, kind in targets:
            cls = asset_class_map.get(sym)
            is_deriv = InstrumentClassifier.is_derivative(
                symbol=sym, name=name, asset_class=cls
            )
            quote = None
            try:
                if is_deriv:
                    quote = self._quote_from_tr(tr_quotes.get(sym))
                    if quote is None:
                        quote = self._quote_from_tr(await pytr.fetch_ticker_quote(sym))
                else:
                    quote = quote_cache.get(sym)
            except Exception as exc:
                logger.warning("看板报价 %s 失败: %s", sym, exc)

            qty = pos.quantity if pos else None
            avg = pos.avg_cost if pos else None
            pnl_mode = "position" if src == "holding" else "intraday"
            inst = await self._build_instrument(
                symbol=sym,
                name=name,
                source=src,
                quote=quote,
                quantity=qty,
                avg_cost=avg,
                symbol_kind=kind,
                pnl_mode=pnl_mode,
            )
            if src == "holding":
                holdings_out.append(inst)
            else:
                watchlist_out.append(inst)

        await self.db.flush()

        return {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "holdings": holdings_out,
            "watchlist": watchlist_out,
            "chart_note": (
                "持仓：正股 Yahoo / 衍生品 TR；持仓涨跌幅 = 现价相对成本价。"
                "Watchlist：按所选周期涨跌（Yahoo）。"
                "日图 10 分钟、周图 1 小时、月图 4 小时、年/Max 24 小时（卖出价/Ask）。"
            ),
        }

    async def prune_old_snapshots(self, keep_days: int = 180) -> int:
        cutoff = datetime.now(timezone.utc) - timedelta(days=keep_days)
        result = await self.db.execute(
            delete(TrPriceSnapshot).where(TrPriceSnapshot.recorded_at < cutoff)
        )
        return result.rowcount or 0
