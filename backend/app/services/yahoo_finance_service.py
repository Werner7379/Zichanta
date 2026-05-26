"""Yahoo Finance 行情与走势（httpx，无需 yfinance）。"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.services.tr_pytr_service import CHART_RANGE_LABELS, TradeRepublicPytrService

logger = logging.getLogger(__name__)

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

_SEARCH_URL = "https://query2.finance.yahoo.com/v1/finance/search"
_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"

# (yahoo_range, interval, price_field, bucket_minutes) — bucket_minutes 用于重采样目标粒度
# 卖出价用 K 线收盘价（close）
_RANGE_MAP: Dict[str, Tuple[str, str, str, Optional[int]]] = {
    "1d": ("1d", "5m", "close", 10),   # Yahoo 无 10m，5m 重采样为 10m
    "1w": ("5d", "1h", "close", 60),    # 每 1 小时
    "1m": ("1mo", "1h", "close", 240),  # 每 4 小时
    "1y": ("1y", "1d", "close", 1440),  # 每 24 小时
    "max": ("max", "1d", "close", 1440),
}

_INTRADAY_INTERVALS = frozenset({"1m", "2m", "5m", "10m", "15m", "30m", "1h", "90m"})

_BUCKET_LABELS: Dict[str, str] = {
    "1d": "每 10 分钟",
    "1w": "每 1 小时",
    "1m": "每 4 小时",
    "1y": "每 24 小时",
    "max": "每 24 小时",
}


def _bucket_points(points: List[dict], bucket_minutes: int) -> List[dict]:
    if bucket_minutes <= 0 or not points:
        return points
    bucket_seconds = bucket_minutes * 60
    buckets: dict[int, dict] = {}
    for p in points:
        raw_ts = p.get("recorded_at")
        if not raw_ts:
            continue
        ts = datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00"))
        key = int(ts.timestamp()) // bucket_seconds
        buckets[key] = p
    return [buckets[k] for k in sorted(buckets)]


class YahooFinanceService:
    def __init__(self, timeout: float = 20.0) -> None:
        self._timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {"User-Agent": _USER_AGENT}

    async def _get_json(self, url: str, params: Optional[dict] = None) -> Any:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(url, params=params, headers=self._headers())
            resp.raise_for_status()
            return resp.json()

    async def search_symbols(self, q: str, limit: int = 8) -> List[dict]:
        q = (q or "").strip()
        if not q:
            return []
        try:
            data = await self._get_json(_SEARCH_URL, {"q": q, "quotesCount": limit})
        except Exception as exc:
            logger.warning("Yahoo 搜索失败 (%s): %s", q, exc)
            return []

        quotes = data.get("quotes") if isinstance(data, dict) else None
        if not isinstance(quotes, list):
            return []

        results: List[dict] = []
        for item in quotes:
            if not isinstance(item, dict):
                continue
            symbol = (item.get("symbol") or "").strip()
            if not symbol:
                continue
            results.append(
                {
                    "symbol": symbol.upper(),
                    "name": (item.get("shortname") or item.get("longname") or symbol).strip(),
                    "exchange": (item.get("exchange") or item.get("exchDisp") or "").strip(),
                    "quoteType": (item.get("quoteType") or "").strip(),
                }
            )
            if len(results) >= limit:
                break
        return results

    @staticmethod
    def _decimal_from_meta(meta: dict, *keys: str) -> Optional[Decimal]:
        for key in keys:
            val = meta.get(key)
            if val is None:
                continue
            try:
                return Decimal(str(val)).quantize(Decimal("0.01"))
            except (InvalidOperation, TypeError, ValueError):
                continue
        return None

    @staticmethod
    def _pick_bar_price(
        quote: dict,
        price_field: str,
        index: int,
    ) -> Optional[float]:
        primary = quote.get(price_field) or []
        fallback_key = "close" if price_field == "open" else "open"
        fallback = quote.get(fallback_key) or []
        val: Any = None
        if index < len(primary):
            val = primary[index]
        if val is None and index < len(fallback):
            val = fallback[index]
        if val is None:
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _parse_chart_result(
        result: dict,
        chart_range: str,
        ticker: str,
        *,
        price_field: str = "close",
        interval: str = "1d",
    ) -> dict:
        meta = result.get("meta") or {}
        timestamps = result.get("timestamp") or []
        indicators = result.get("indicators") or {}
        quote_list = indicators.get("quote") or []
        quote: dict = quote_list[0] if quote_list and isinstance(quote_list[0], dict) else {}

        points: List[dict] = []
        prices: List[Decimal] = []
        for i, ts in enumerate(timestamps):
            if ts is None:
                continue
            raw = YahooFinanceService._pick_bar_price(quote, price_field, i)
            if raw is None:
                continue
            try:
                price = Decimal(str(raw)).quantize(Decimal("0.0001"))
            except (InvalidOperation, TypeError, ValueError):
                continue
            iso = datetime.fromtimestamp(float(ts), tz=timezone.utc).isoformat()
            prices.append(price)
            points.append({"recorded_at": iso, "price": price, "ma50": None})

        ma50_list = TradeRepublicPytrService.compute_ma50(prices)
        for i, ma in enumerate(ma50_list):
            if i < len(points):
                points[i]["ma50"] = ma

        current_price = YahooFinanceService._decimal_from_meta(
            meta, "regularMarketPrice", "previousClose", "chartPreviousClose"
        )
        if current_price is None and prices:
            current_price = prices[-1]

        ref_price: Optional[Decimal] = None
        if chart_range == "1d":
            ref_price = YahooFinanceService._decimal_from_meta(
                meta, "regularMarketOpen", "chartPreviousClose", "previousClose"
            )
        elif points:
            ref_price = points[0]["price"]

        change_amount: Optional[Decimal] = None
        change_pct: Optional[Decimal] = None
        if current_price is not None and ref_price is not None and ref_price != 0:
            change_amount = (current_price - ref_price).quantize(Decimal("0.01"))
            change_pct = (change_amount / ref_price * Decimal("100")).quantize(Decimal("0.01"))

        pe_ratio = YahooFinanceService._decimal_from_meta(meta, "trailingPE")
        forward_pe = YahooFinanceService._decimal_from_meta(meta, "forwardPE")
        currency = (meta.get("currency") or "").upper().strip() or None

        sym = (meta.get("symbol") or ticker).upper()
        error = None if points else "Yahoo 未返回该周期走势数据"
        chart_note = None
        if points:
            bucket_label = _BUCKET_LABELS.get(chart_range, "")
            if interval == "1d" and price_field == "close":
                chart_note = (
                    f"Yahoo Finance 日 K（收盘价），共 {len(points)} 个交易日；"
                    "MA50 基于同一序列计算。"
                )
            elif interval in _INTRADAY_INTERVALS:
                chart_note = (
                    f"Yahoo Finance（{bucket_label} · 收盘价），共 {len(points)} 个点位。"
                )
            else:
                chart_note = f"Yahoo Finance 走势（{bucket_label} · 收盘价），共 {len(points)} 个点位。"
            if pe_ratio is not None or forward_pe is not None:
                chart_note += " PE 来自 Yahoo。"

        return {
            "symbol": sym,
            "range": chart_range,
            "range_label": CHART_RANGE_LABELS.get(chart_range, chart_range),
            "current_price": current_price,
            "currency": currency,
            "change_amount": change_amount,
            "change_pct": change_pct,
            "pe_ratio": pe_ratio,
            "forward_pe": forward_pe,
            "points": points,
            "chart_note": chart_note,
            "error": error,
        }

    async def fetch_chart(self, ticker: str, chart_range: str = "1d") -> dict:
        if chart_range not in _RANGE_MAP:
            raise ValueError(f"不支持的周期: {chart_range}")

        sym = ticker.upper().strip()
        yahoo_range, interval, price_field, bucket_minutes = _RANGE_MAP[chart_range]
        url = _CHART_URL.format(ticker=sym)
        params: dict[str, str] = {"range": yahoo_range, "interval": interval}
        if interval in _INTRADAY_INTERVALS:
            params["includePrePost"] = "true"

        empty = {
            "symbol": sym,
            "range": chart_range,
            "range_label": CHART_RANGE_LABELS.get(chart_range, chart_range),
            "current_price": None,
            "currency": None,
            "change_amount": None,
            "change_pct": None,
            "pe_ratio": None,
            "forward_pe": None,
            "points": [],
            "chart_note": None,
            "error": "Yahoo 请求失败",
        }

        try:
            data = await self._get_json(url, params)
        except Exception as exc:
            logger.warning("Yahoo 走势失败 (%s, %s): %s", sym, chart_range, exc)
            return {**empty, "error": f"Yahoo 拉取走势失败: {exc}"}

        chart = data.get("chart") if isinstance(data, dict) else None
        results = chart.get("result") if isinstance(chart, dict) else None
        if not results or not isinstance(results, list):
            return {**empty, "error": "Yahoo 返回空数据"}

        result = results[0]
        if not isinstance(result, dict):
            return {**empty, "error": "Yahoo 返回格式异常"}

        parsed = self._parse_chart_result(
            result,
            chart_range,
            sym,
            price_field=price_field,
            interval=interval,
        )
        if bucket_minutes and parsed.get("points"):
            parsed["points"] = _bucket_points(parsed["points"], bucket_minutes)
            if parsed["points"]:
                parsed["current_price"] = parsed["points"][-1]["price"]
                if chart_range == "1d" and len(parsed["points"]) > 1:
                    ref = parsed["points"][0]["price"]
                    cur = parsed["points"][-1]["price"]
                    if ref and ref != 0:
                        change_amount = (cur - ref).quantize(Decimal("0.01"))
                        change_pct = (change_amount / ref * Decimal("100")).quantize(
                            Decimal("0.01")
                        )
                        parsed["change_amount"] = change_amount
                        parsed["change_pct"] = change_pct
                bucket_label = _BUCKET_LABELS.get(chart_range, "")
                parsed["chart_note"] = (
                    f"Yahoo Finance（{bucket_label} · 收盘价），共 {len(parsed['points'])} 个点位。"
                )
        return parsed

    async def fetch_quote(self, ticker: str) -> Optional[dict]:
        """当前价与涨跌幅（基于 1 日走势 meta）。"""
        chart = await self.fetch_chart(ticker, "1d")
        if chart.get("error") and not chart.get("current_price"):
            return None
        return {
            "last_price": chart.get("current_price"),
            "currency": chart.get("currency"),
            "change_pct": chart.get("change_pct"),
            "change_amount": chart.get("change_amount"),
        }
