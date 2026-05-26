"""统一报价/图表入口（含缓存与数据源策略）。"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Dict, Optional

from app.services.cache_store import CacheStore
from app.services.instrument_classifier import InstrumentClass, InstrumentClassifier
from app.services.market_data_service import MarketDataService


@dataclass
class CachePolicy:
    quote_ttl_seconds: int = 120
    chart_ttl_by_range: Dict[str, int] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.chart_ttl_by_range is None:
            self.chart_ttl_by_range = {
                "1d": 300,
                "1w": 900,
                "1m": 1800,
                "1y": 7200,
                "max": 7200,
            }


class MarketFacade:
    def __init__(self, market: MarketDataService, policy: Optional[CachePolicy] = None):
        self.market = market
        self.policy = policy or CachePolicy()

    @staticmethod
    def _quote_key(symbol: str, cls: InstrumentClass) -> str:
        return f"quote:v2:{cls.value}:{symbol.upper()}"

    @staticmethod
    def _chart_key(symbol: str, chart_range: str, cls: InstrumentClass) -> str:
        return f"chart:v2:{cls.value}:{symbol.upper()}:{chart_range}"

    async def get_quote(
        self,
        symbol: str,
        *,
        name: Optional[str],
        asset_class: Optional[str],
        reference_price=None,
        force_refresh: bool = False,
    ) -> Optional[dict]:
        cls = InstrumentClassifier.classify(
            symbol=symbol, name=name, asset_class=asset_class
        )
        cache_key = self._quote_key(symbol, cls)
        if not force_refresh:
            cached = await CacheStore.get_json(cache_key)
            if isinstance(cached, dict):
                return cached

        quote = await self.market.fetch_quote_for_symbol(
            symbol,
            name=name,
            asset_class=cls.value,
            reference_price=reference_price,
        )
        if quote:
            await CacheStore.set_json(cache_key, quote, self.policy.quote_ttl_seconds)
        return quote

    async def get_quotes_batch(
        self,
        items: list[tuple[str, Optional[str], Optional[str], object]],
        *,
        force_refresh: bool = False,
    ) -> dict[str, Optional[dict]]:
        jobs = [
            self.get_quote(
                sym,
                name=name,
                asset_class=asset_class,
                reference_price=reference_price,
                force_refresh=force_refresh,
            )
            for sym, name, asset_class, reference_price in items
        ]
        results = await asyncio.gather(*jobs, return_exceptions=True)
        out: dict[str, Optional[dict]] = {}
        for (sym, _, _, _), result in zip(items, results):
            out[sym] = result if not isinstance(result, Exception) else None
        return out

    async def get_chart(
        self,
        symbol: str,
        chart_range: str,
        *,
        name: Optional[str],
        asset_class: Optional[str],
        reference_price=None,
        force_refresh: bool = False,
    ) -> dict:
        cls = InstrumentClassifier.classify(
            symbol=symbol, name=name, asset_class=asset_class
        )
        cache_key = self._chart_key(symbol, chart_range, cls)
        if not force_refresh:
            cached = await CacheStore.get_json(cache_key)
            if isinstance(cached, dict):
                return cached
        data = await self.market.fetch_chart(
            symbol,
            chart_range,
            name=name,
            asset_class=cls.value,
            reference_price=reference_price,
        )
        ttl = self.policy.chart_ttl_by_range.get(chart_range, 600)
        await CacheStore.set_json(cache_key, data, ttl)
        return data
