"""市场数据路由 — Yahoo Finance 与 TR 回退。"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from decimal import Decimal
from typing import List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AppSetting
from app.services.instrument_classifier import InstrumentClassifier
from app.services.settings_service import EffectiveSettings
from app.services.tr_pytr_service import TradeRepublicPytrService
from app.services.yahoo_finance_service import YahooFinanceService

logger = logging.getLogger(__name__)

_ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
_US_EXCHANGE_HINTS = frozenset(
    {"NMS", "NYQ", "NGM", "NCM", "ASE", "PCX", "BTS", "US", "NASDAQ", "NYSE", "AMEX"}
)
_YAHOO_SUFFIX_BY_SLUG = {
    "TDG": ".DE",
    "TUB": ".DE",
    "LSX": ".DE",
    "XETR": ".DE",
    "FRA": ".DE",
    "GER": ".DE",
    "EPA": ".PA",
    "PAR": ".PA",
    "LSE": ".L",
    "AEX": ".AS",
    "SIX": ".SW",
    "MIL": ".MI",
    "BIT": ".MI",
    "STO": ".ST",
    "HEL": ".HE",
    "OSL": ".OL",
    "CPH": ".CO",
}
_YAHOO_TICKER_CACHE_KEY = "yahoo_ticker_cache"
_EQUITY_QUOTE_TYPES = frozenset({"EQUITY", "ETF", ""})
_PRICE_SANITY_MIN_RATIO = Decimal("0.15")
_PRICE_SANITY_MAX_RATIO = Decimal("6.0")
_TR_TARGET_CURRENCY = "EUR"
# Yahoo FX: 1 EUR = X units of foreign currency
_FX_YAHOO_PAIRS: dict[str, str] = {
    "USD": "EURUSD=X",
    "HKD": "EURHKD=X",
    "GBP": "EURGBP=X",
    "CHF": "EURCHF=X",
    "JPY": "EURJPY=X",
    "CNY": "EURCNY=X",
    "SEK": "EURSEK=X",
    "NOK": "EURNOK=X",
    "DKK": "EURDKK=X",
    "PLN": "EURPLN=X",
    "CAD": "EURCAD=X",
    "AUD": "EURAUD=X",
}
_TICKER_CURRENCY_SUFFIX: dict[str, str] = {
    ".HK": "HKD",
    ".DE": "EUR",
    ".MI": "EUR",
    ".PA": "EUR",
    ".AS": "EUR",
    ".L": "GBP",
    ".SW": "CHF",
    ".ST": "SEK",
    ".HE": "EUR",
    ".OL": "NOK",
    ".CO": "DKK",
    ".TO": "CAD",
    ".AX": "AUD",
}


def is_isin(symbol: str) -> bool:
    return InstrumentClassifier.is_isin(symbol)


def is_derivative_instrument(
    name: Optional[str], asset_class: Optional[str] = None
) -> bool:
    """兼容旧接口：统一委托 InstrumentClassifier。"""
    return InstrumentClassifier.is_derivative(
        symbol=None,
        name=name,
        asset_class=asset_class,
    )


def _format_yahoo_symbol(symbol_at_exchange: str, exchange_slug: str) -> str:
    sym = symbol_at_exchange.strip().upper()
    if "." in sym:
        return sym
    slug = (exchange_slug or "").upper()
    if any(h in slug for h in _US_EXCHANGE_HINTS):
        return sym
    for key, suffix in _YAHOO_SUFFIX_BY_SLUG.items():
        if key in slug:
            return f"{sym}{suffix}"
    return sym


def _is_us_isin(isin: str) -> bool:
    return (isin or "").upper().startswith("US")


def _yahoo_ticker_candidates_from_instrument(
    instrument: dict, *, isin: Optional[str] = None
) -> List[str]:
    exchanges = instrument.get("exchanges") or []
    if not isinstance(exchanges, list):
        return []

    def score(ex: dict) -> int:
        slug = (ex.get("slug") or ex.get("exchangeId") or "").upper()
        sym = (ex.get("symbolAtExchange") or "").strip()
        if not sym:
            return -1
        s = 0
        if any(h in slug for h in _US_EXCHANGE_HINTS):
            s += 100
        if slug in ("LSX", "TDG", "TUB"):
            s -= 50
        return s

    ranked = sorted(
        (ex for ex in exchanges if isinstance(ex, dict)),
        key=score,
        reverse=True,
    )
    seen: set[str] = set()
    candidates: List[str] = []
    for ex in ranked:
        raw = (ex.get("symbolAtExchange") or "").strip()
        if not raw:
            continue
        slug = (ex.get("slug") or ex.get("exchangeId") or "").upper()
        is_us_ex = any(h in slug for h in _US_EXCHANGE_HINTS)
        formatted = _format_yahoo_symbol(raw, slug)
        variants: List[str] = []
        if is_us_ex:
            variants.append(raw.upper())
        elif formatted != raw.upper():
            variants.append(formatted)
        else:
            variants.append(raw.upper())
        if isin and _is_us_isin(isin) and not is_us_ex and formatted not in variants:
            variants.append(formatted)
        for sym in variants:
            if sym and sym not in seen:
                seen.add(sym)
                candidates.append(sym)
    return candidates


def _infer_ticker_currency(ticker: str) -> Optional[str]:
    sym = (ticker or "").upper().strip()
    if not sym:
        return None
    for suffix, currency in sorted(
        _TICKER_CURRENCY_SUFFIX.items(), key=lambda x: len(x[0]), reverse=True
    ):
        if sym.endswith(suffix):
            return currency
    if is_isin(sym):
        return None
    if "." not in sym and re.match(r"^[A-Z]{1,5}$", sym):
        return "USD"
    return None


def _currency_mismatch_penalty(currency: Optional[str]) -> float:
    cur = (currency or "").upper()
    if not cur or cur == _TR_TARGET_CURRENCY:
        return 0.0
    return 1.0


class MarketDataService:
    def __init__(
        self,
        db: Optional[AsyncSession] = None,
        effective: Optional[EffectiveSettings] = None,
    ) -> None:
        self.db = db
        self._effective = effective
        self._yahoo = YahooFinanceService()
        self._fx_per_eur_cache: dict[str, Decimal] = {}

    @property
    def effective(self) -> EffectiveSettings:
        if self._effective is not None:
            return self._effective
        return EffectiveSettings.from_env()

    async def search_market(self, q: str, limit: int = 8) -> List[dict]:
        return await self._yahoo.search_symbols(q, limit=limit)

    async def _load_ticker_cache(self) -> dict[str, str]:
        if self.db is None:
            return {}
        row = await self.db.get(AppSetting, _YAHOO_TICKER_CACHE_KEY)
        if not row or not row.value:
            return {}
        try:
            data = json.loads(row.value)
            if isinstance(data, dict):
                return {k.upper(): str(v).upper() for k, v in data.items()}
        except json.JSONDecodeError:
            pass
        return {}

    async def _save_ticker_cache(self, isin: str, ticker: str) -> None:
        if self.db is None:
            return
        cache = await self._load_ticker_cache()
        cache[isin.upper()] = ticker.upper()
        payload = json.dumps(cache, ensure_ascii=False)
        row = await self.db.get(AppSetting, _YAHOO_TICKER_CACHE_KEY)
        if row:
            row.value = payload
        else:
            self.db.add(AppSetting(key=_YAHOO_TICKER_CACHE_KEY, value=payload))
        await self.db.flush()

    @staticmethod
    def _price_ratio_sane(
        quote_price: Decimal, reference_price: Decimal
    ) -> bool:
        if reference_price <= 0 or quote_price <= 0:
            return True
        ratio = quote_price / reference_price
        return _PRICE_SANITY_MIN_RATIO <= ratio <= _PRICE_SANITY_MAX_RATIO

    async def _units_of_currency_per_eur(self, currency: str) -> Optional[Decimal]:
        cur = (currency or "").upper().strip()
        if cur == _TR_TARGET_CURRENCY:
            return Decimal("1")
        if cur in self._fx_per_eur_cache:
            return self._fx_per_eur_cache[cur]
        pair = _FX_YAHOO_PAIRS.get(cur)
        if not pair:
            return None
        try:
            chart = await self._yahoo.fetch_chart(pair, "1d")
            rate = chart.get("current_price")
            if rate is None or Decimal(str(rate)) <= 0:
                return None
            self._fx_per_eur_cache[cur] = Decimal(str(rate))
            return self._fx_per_eur_cache[cur]
        except Exception:
            return None

    async def convert_to_eur(
        self, price: Decimal, currency: Optional[str]
    ) -> Optional[Decimal]:
        if price <= 0:
            return None
        cur = (currency or _TR_TARGET_CURRENCY).upper().strip()
        if cur == _TR_TARGET_CURRENCY:
            return price.quantize(Decimal("0.0001"))
        per_eur = await self._units_of_currency_per_eur(cur)
        if not per_eur or per_eur <= 0:
            return None
        return (price / per_eur).quantize(Decimal("0.0001"))

    async def _fetch_ticker_quote_raw(
        self, ticker: str
    ) -> Optional[tuple[Decimal, str]]:
        try:
            data = await self._yahoo.fetch_chart(ticker, "1d")
            cp = data.get("current_price")
            if cp is None:
                points = data.get("points") or []
                if points:
                    cp = points[-1].get("price")
            if cp is None:
                return None
            currency = (
                (data.get("currency") or _infer_ticker_currency(ticker) or "")
                .upper()
                .strip()
            )
            if not currency:
                return None
            return Decimal(str(cp)), currency
        except Exception:
            return None

    async def _fetch_ticker_price_eur(self, ticker: str) -> Optional[Decimal]:
        raw = await self._fetch_ticker_quote_raw(ticker)
        if not raw:
            return None
        price, currency = raw
        return await self.convert_to_eur(price, currency)

    async def _fetch_ticker_current_price(self, ticker: str) -> Optional[Decimal]:
        return await self._fetch_ticker_price_eur(ticker)

    async def _validate_yahoo_ticker(
        self,
        ticker: str,
        *,
        reference_price: Optional[Decimal] = None,
    ) -> bool:
        price = await self._fetch_ticker_current_price(ticker)
        if price is None or price <= 0:
            return False
        if reference_price and reference_price > 0:
            return self._price_ratio_sane(price, reference_price)
        return True

    async def _pick_best_ticker(
        self,
        candidates: List[str],
        *,
        reference_price: Optional[Decimal] = None,
        target_currency: str = _TR_TARGET_CURRENCY,
    ) -> Optional[str]:
        best_ticker: Optional[str] = None
        best_score: Optional[float] = None
        seen: set[str] = set()
        for idx, ticker in enumerate(candidates):
            t = ticker.upper().strip()
            if not t or t in seen:
                continue
            seen.add(t)
            raw = await self._fetch_ticker_quote_raw(t)
            if not raw:
                continue
            native_price, currency = raw
            if target_currency == _TR_TARGET_CURRENCY:
                price = await self.convert_to_eur(native_price, currency)
            else:
                price = native_price
            if price is None or price <= 0:
                continue
            if reference_price and reference_price > 0:
                if not self._price_ratio_sane(price, reference_price):
                    continue
                score = abs(float(price / reference_price) - 1.0)
                score += _currency_mismatch_penalty(currency)
            else:
                score = float(idx) + _currency_mismatch_penalty(currency)
            if best_score is None or score < best_score:
                best_score = score
                best_ticker = t
        return best_ticker

    async def _tr_ticker_candidates(self, isin: str) -> List[str]:
        pytr = TradeRepublicPytrService(self.effective)
        if not pytr.configured:
            return []
        sym = isin.upper().strip()

        def _sync_fetch() -> List[str]:
            tr = pytr._create_client()
            if not tr.resume_websession():
                return []

            async def _once() -> List[str]:
                candidates: List[str] = []
                seen: set[str] = set()
                try:
                    for fetch in (
                        tr.instrument_details(sym),
                        tr.stock_details(sym),
                    ):
                        sub_id = await fetch
                        try:
                            _, sub, resp = await asyncio.wait_for(tr.recv(), timeout=10)
                            await tr.unsubscribe(sub_id)
                            if not isinstance(resp, dict):
                                continue
                            if sub.get("type") in ("instrument", "stockDetails"):
                                for c in _yahoo_ticker_candidates_from_instrument(
                                    resp, isin=sym
                                ):
                                    if c not in seen:
                                        seen.add(c)
                                        candidates.append(c)
                        except asyncio.TimeoutError:
                            await tr.unsubscribe(sub_id)
                    return candidates
                finally:
                    await tr.close()

            return asyncio.run(_once())

        try:
            return await pytr._run(_sync_fetch)
        except Exception as exc:
            logger.warning("ISIN %s TR ticker 候选失败: %s", isin, exc)
            return []

    async def _search_ticker_candidates(
        self, name: str, isin: Optional[str] = None
    ) -> List[str]:
        queries: List[str] = []
        clean = (name or "").strip()
        if clean:
            queries.append(clean)
        if isin:
            queries.append(isin)

        seen_queries: set[str] = set()
        candidates: List[str] = []
        for q in queries:
            if not q or q in seen_queries:
                continue
            seen_queries.add(q)
            try:
                rows = await self._yahoo.search_symbols(q, limit=10)
            except Exception as exc:
                logger.debug("Yahoo 搜索 %s 失败: %s", q, exc)
                continue
            for row in rows:
                if row.get("quoteType") not in _EQUITY_QUOTE_TYPES:
                    continue
                sym = (row.get("symbol") or "").upper().strip()
                if sym:
                    candidates.append(sym)
        return candidates

    async def _resolve_yahoo_ticker_from_tr(
        self,
        isin: str,
        *,
        reference_price: Optional[Decimal] = None,
    ) -> Optional[str]:
        candidates = await self._tr_ticker_candidates(isin)
        return await self._pick_best_ticker(
            candidates, reference_price=reference_price
        )

    async def _resolve_yahoo_ticker_by_search(
        self,
        name: str,
        isin: Optional[str] = None,
        *,
        reference_price: Optional[Decimal] = None,
    ) -> Optional[str]:
        candidates = await self._search_ticker_candidates(name, isin)
        return await self._pick_best_ticker(
            candidates, reference_price=reference_price
        )

    async def resolve_yahoo_ticker(
        self,
        isin: str,
        *,
        name: Optional[str] = None,
        reference_price: Optional[Decimal] = None,
        skip_tr: bool = False,
    ) -> Optional[str]:
        sym = isin.upper().strip()
        if not is_isin(sym):
            return sym

        cache = await self._load_ticker_cache()
        if sym in cache:
            cached = cache[sym]
            if await self._validate_yahoo_ticker(
                cached, reference_price=reference_price
            ):
                return cached

        merged: List[str] = []
        seen: set[str] = set()
        batches: List[List[str]] = []
        if not skip_tr:
            batches.append(await self._tr_ticker_candidates(sym))
        if name:
            batches.append(await self._search_ticker_candidates(name, sym))
        for batch in batches:
            for candidate in batch:
                t = candidate.upper().strip()
                if t and t not in seen:
                    seen.add(t)
                    merged.append(t)

        ticker = await self._pick_best_ticker(
            merged, reference_price=reference_price
        )

        if ticker:
            await self._save_ticker_cache(sym, ticker)
        return ticker

    async def _normalize_chart_to_eur(self, data: dict, ticker: str) -> dict:
        cp = data.get("current_price")
        if cp is None:
            data.setdefault("currency", _TR_TARGET_CURRENCY)
            return data
        currency = (
            data.get("currency") or _infer_ticker_currency(ticker) or ""
        ).upper()
        if not currency or currency == _TR_TARGET_CURRENCY:
            data["currency"] = _TR_TARGET_CURRENCY
            return data

        async def to_eur(val) -> Optional[Decimal]:
            if val is None:
                return None
            return await self.convert_to_eur(Decimal(str(val)), currency)

        eur = await to_eur(cp)
        if eur is None:
            data["error"] = data.get("error") or f"无法将 {currency} 报价换算为 EUR"
            data["current_price"] = None
            return data
        data["current_price_original"] = cp
        data["currency_original"] = currency
        data["current_price"] = eur
        data["currency"] = _TR_TARGET_CURRENCY

        change_amount = data.get("change_amount")
        if change_amount is not None:
            converted = await to_eur(change_amount)
            if converted is not None:
                data["change_amount"] = converted.quantize(Decimal("0.01"))

        points = data.get("points") or []
        if points:
            normalized_points = []
            for p in points:
                row = dict(p)
                price_eur = await to_eur(p.get("price"))
                if price_eur is None:
                    continue
                row["price"] = price_eur
                if p.get("ma50") is not None:
                    ma_eur = await to_eur(p.get("ma50"))
                    row["ma50"] = ma_eur
                normalized_points.append(row)
            data["points"] = normalized_points
        return data

    async def fetch_chart(
        self,
        symbol: str,
        chart_range: str = "1d",
        *,
        name: Optional[str] = None,
        asset_class: Optional[str] = None,
        reference_price: Optional[Decimal] = None,
        skip_tr: bool = False,
        skip_pytr: bool = False,
        db: Optional[AsyncSession] = None,
        effective_settings: Optional[EffectiveSettings] = None,
    ) -> dict:
        if effective_settings is not None:
            self._effective = effective_settings
        if db is not None:
            self.db = db

        sym = (symbol or "").upper().strip()
        if not is_isin(sym):
            data = await self._yahoo.fetch_chart(sym, chart_range)
            return await self._normalize_chart_to_eur(data, sym)

        is_deriv = is_derivative_instrument(name, asset_class)
        if is_deriv:
            pytr = TradeRepublicPytrService(self.effective)
            data = await pytr.fetch_instrument_chart(sym, chart_range)
            note = data.get("chart_note") or ""
            data["chart_note"] = (
                f"{note} 衍生品走势与报价均来自 Trade Republic（Ask/卖出价）。".strip()
                if note
                else "衍生品走势来自 Trade Republic（Ask/卖出价）。"
            )
            return data

        yahoo_ticker: Optional[str] = None
        if not is_deriv:
            yahoo_ticker = await self.resolve_yahoo_ticker(
                sym, name=name, reference_price=reference_price, skip_tr=skip_tr
            )
        if yahoo_ticker:
            data = await self._yahoo.fetch_chart(yahoo_ticker, chart_range)
            data["symbol"] = sym
            data = await self._normalize_chart_to_eur(data, yahoo_ticker)
            if data.get("points"):
                note = data.get("chart_note") or ""
                extra = f"Yahoo: {yahoo_ticker}"
                if data.get("currency_original"):
                    extra += f" ({data['currency_original']}→EUR)"
                data["chart_note"] = f"{note} {extra}".strip() if note else extra
                return data

        if skip_pytr and not is_deriv:
            return {
                "symbol": sym,
                "points": [],
                "current_price": None,
                "error": "未能获取 Yahoo 报价",
            }

        pytr = TradeRepublicPytrService(self.effective)
        fallback = await pytr.fetch_instrument_chart(sym, chart_range)
        note = fallback.get("chart_note") or ""
        if is_deriv:
            tr_note = "Yahoo 无衍生品数据，走势来自 Trade Republic。"
        elif fallback.get("points"):
            tr_note = "未能映射 Yahoo ticker，走势来自 Trade Republic。"
        else:
            tr_note = "未能映射 Yahoo ticker；请确认 TR 已连接或稍后重试。"
        fallback["chart_note"] = f"{note} {tr_note}".strip() if note else tr_note
        return fallback

    async def fetch_quote_for_ticker(self, ticker: str) -> Optional[dict]:
        return await self._yahoo.fetch_quote(ticker)

    async def fetch_quote_for_symbol(
        self,
        symbol: str,
        *,
        name: Optional[str] = None,
        asset_class: Optional[str] = None,
        reference_price: Optional[Decimal] = None,
    ) -> Optional[dict]:
        """报价：正股优先 Yahoo；衍生品仅 TR（Ask/Last）。"""
        sym = (symbol or "").upper().strip()
        if not sym:
            return None

        is_deriv = is_derivative_instrument(name, asset_class)
        if is_isin(sym) and is_deriv:
            pytr = TradeRepublicPytrService(self.effective)
            quote = await pytr.fetch_ticker_quote(sym)
            if not quote:
                return None
            last = (
                quote.get("ask_price")
                or quote.get("last_price")
                or quote.get("bid_price")
            )
            if last is None:
                return None
            return {
                "last_price": Decimal(str(last)).quantize(Decimal("0.0001")),
                "ask_price": quote.get("ask_price"),
                "bid_price": quote.get("bid_price"),
                "currency": _TR_TARGET_CURRENCY,
            }

        yahoo_ticker: Optional[str] = None
        if is_isin(sym):
            yahoo_ticker = await self.resolve_yahoo_ticker(
                sym,
                name=name,
                reference_price=reference_price,
                skip_tr=True,
            )
        else:
            yahoo_ticker = sym

        if yahoo_ticker:
            raw = await self._fetch_ticker_quote_raw(yahoo_ticker)
            if raw:
                native_price, currency = raw
                eur = await self.convert_to_eur(native_price, currency)
                if eur is not None:
                    chart = await self._yahoo.fetch_chart(yahoo_ticker, "1d")
                    change_pct = chart.get("change_pct")
                    change_amount = chart.get("change_amount")
                    if change_amount is not None and currency != _TR_TARGET_CURRENCY:
                        converted = await self.convert_to_eur(
                            Decimal(str(change_amount)), currency
                        )
                        change_amount = converted
                    elif change_amount is not None:
                        change_amount = Decimal(str(change_amount)).quantize(Decimal("0.01"))
                    return {
                        "last_price": eur,
                        "currency": _TR_TARGET_CURRENCY,
                        "change_amount": change_amount,
                        "change_pct": change_pct,
                    }

        if is_isin(sym):
            pytr = TradeRepublicPytrService(self.effective)
            quote = await pytr.fetch_ticker_quote(sym)
            if quote:
                last = (
                    quote.get("ask_price")
                    or quote.get("last_price")
                    or quote.get("bid_price")
                )
                if last is not None:
                    return {
                        "last_price": Decimal(str(last)).quantize(Decimal("0.0001")),
                        "ask_price": quote.get("ask_price"),
                        "bid_price": quote.get("bid_price"),
                        "currency": _TR_TARGET_CURRENCY,
                    }
        return None

    async def validate_ticker(self, symbol: str) -> Optional[dict]:
        """通过 Yahoo 搜索或报价校验股票代码，返回 {symbol, name}。"""
        sym = symbol.upper().strip()
        if not sym:
            return None

        matches = await self._yahoo.search_symbols(sym, limit=5)
        for m in matches:
            if m["symbol"] == sym:
                return {"symbol": sym, "name": m["name"]}

        quote = await self._yahoo.fetch_quote(sym)
        if quote and quote.get("last_price") is not None:
            name = sym
            if matches:
                name = matches[0].get("name") or sym
            return {"symbol": sym, "name": name}

        if matches:
            first = matches[0]
            return {"symbol": first["symbol"], "name": first["name"]}

        return None
