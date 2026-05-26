"""Trade Republic 自动同步 — 基于 pytr 非官方 API。"""

from __future__ import annotations

import asyncio
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# 前端周期标签；走势优先 aggregateHistory（Ask 价），失败时回退 performance
CHART_RANGE_LABELS: Dict[str, str] = {
    "1d": "1日",
    "1w": "1周",
    "1m": "1月",
    "1y": "1年",
    "max": "Max",
}

# chart_range -> performance 字段（周期起点参考价）
PERF_REF_BY_RANGE: Dict[str, Tuple[str, ...]] = {
    "1d": (),  # 1日特殊处理：open/pre + high/low
    "1w": ("price_5d",),
    "1m": ("price_1m",),
    "1y": ("price_1y",),
    "max": ("price_5y", "price_3y", "price_1y"),
}

RANGE_LOOKBACK_DAYS: Dict[str, int] = {
    "1w": 5,
    "1m": 30,
    "1y": 365,
    "max": 365 * 5,
}

# chart_range -> (TR timeframe, resolution_ms, bucket_minutes, 粒度说明)
TR_CHART_CONFIG: Dict[str, Tuple[str, int, int, str]] = {
    "1d": ("1d", 600_000, 10, "每 10 分钟"),
    "1w": ("5d", 3_600_000, 60, "每 1 小时"),
    "1m": ("1m", 14_400_000, 240, "每 4 小时"),
    "1y": ("1y", 86_400_000, 1440, "每 24 小时"),
    "max": ("max", 86_400_000, 1440, "每 24 小时"),
}

_PE_KEYS = (
    "priceToEarnings",
    "priceToEarningsRatio",
    "peRatio",
    "trailingPe",
    "trailingPE",
    "pe",
)
_FORWARD_PE_KEYS = (
    "forwardPriceToEarnings",
    "forwardPe",
    "forwardPE",
    "forwardPriceToEarningsRatio",
    "priceToEarningsForward",
    "forwardPeRatio",
)

from app.config import Settings
from app.models import AssetType
from app.services.portfolio_service import PortfolioService, _ISIN_RE
from app.services.settings_service import EffectiveSettings

logger = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pytr")
_client_lock = threading.Lock()

_BOND_NAME_PATTERN = re.compile(
    r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|January|February|March|April|May|June|July|August|September|October|November|December|Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember)\.?\s+20\d{2}",
    re.IGNORECASE,
)


class TradeRepublicAuthError(RuntimeError):
    """需要用户完成 Trade Republic 登录验证。"""


class TradeRepublicRateLimitError(TradeRepublicAuthError):
    """Trade Republic API 请求过于频繁（HTTP 429）。"""


def _http_status(exc: Exception) -> Optional[int]:
    try:
        import requests

        if isinstance(exc, requests.HTTPError) and exc.response is not None:
            return exc.response.status_code
    except Exception:
        pass
    text = str(exc)
    for code in (405, 429, 401, 403):
        if str(code) in text:
            return code
    return None


_LOGIN_COOLDOWN_SEC = 60
class TradeRepublicPytrService:
    """封装 pytr 登录与持仓拉取。"""

    _pending_client: Any = None
    _last_login_attempt_at: float = 0.0

    def __init__(self, effective: Optional[EffectiveSettings] = None) -> None:
        self._effective = effective or EffectiveSettings.from_env()

    @property
    def settings(self) -> EffectiveSettings:
        return self._effective

    @property
    def configured(self) -> bool:
        return self._effective.tr_configured

    def _data_dir(self) -> Path:
        path = Path(self.settings.tr_data_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _cookies_file(self) -> Path:
        safe_phone = self.settings.tr_phone.replace("+", "").replace("/", "_")
        return self._data_dir() / f"cookies.{safe_phone}.txt"

    def _create_client(self):
        from pytr.api import TradeRepublicApi

        return TradeRepublicApi(
            phone_no=self.settings.tr_phone,
            pin=self.settings.tr_pin,
            save_cookies=True,
            cookies_file=str(self._cookies_file()),
            waf_token=self.settings.tr_waf_token,
        )

    async def _run(self, func, *args, **kwargs):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(_executor, lambda: func(*args, **kwargs))

    def _mask_phone(self) -> str:
        phone = self.settings.tr_phone
        if len(phone) <= 4:
            return "****"
        return phone[:3] + "****" + phone[-2:]

    def _session_connected_sync(self) -> bool:
        if not self.configured:
            return False
        tr = self._create_client()
        try:
            return tr.resume_websession()
        except Exception as exc:
            logger.warning("Trade Republic 会话检查失败: %s", exc)
            return False

    async def get_status(self) -> Dict[str, Any]:
        if not self.configured:
            return {
                "configured": False,
                "connected": False,
                "message": "请在 backend/.env 设置 TR_PHONE 和 TR_PIN",
            }

        connected = await self._run(self._session_connected_sync)
        return {
            "configured": True,
            "connected": connected,
            "phone_masked": self._mask_phone(),
            "auto_sync_hours": self.settings.tr_auto_sync_hours,
            "message": "已连接，可自动同步" if connected else "需要完成 App 验证码登录",
        }

    @staticmethod
    def _raise_tr_http_error(exc: Exception) -> None:
        """将 requests / pytr 的 HTTP 错误转为可读异常。"""
        try:
            import requests

            if isinstance(exc, requests.HTTPError) and exc.response is not None:
                status = exc.response.status_code
                if status == 429:
                    raise TradeRepublicRateLimitError(
                        "Trade Republic 登录请求过于频繁（429）。"
                        "请等待 5–15 分钟后再试，勿重复点击「连接」。"
                    ) from exc
                if status in (401, 403):
                    raise TradeRepublicAuthError(
                        f"Trade Republic 登录被拒绝（HTTP {status}），请检查手机号与 PIN。"
                    ) from exc
                if status == 405:
                    raise TradeRepublicAuthError(
                        "Trade Republic 拒绝了请求（HTTP 405）。"
                        "这通常是 AWS WAF 验证码过期，请重新点击「连接」；"
                        "若仍失败，可在集成设置将 TR_WAF_TOKEN 改为 playwright。"
                    ) from exc
        except TradeRepublicAuthError:
            raise
        except Exception:
            pass

        text = str(exc)
        if "429" in text:
            raise TradeRepublicRateLimitError(
                "Trade Republic 登录请求过于频繁（429）。"
                "请等待 5–15 分钟后再试，勿重复点击「连接」。"
            ) from exc
        raise exc

    def _ensure_waf_token(self, tr) -> None:
        """登录/resend 前刷新 AWS WAF token（过期会触发 405）。"""
        method = (self.settings.tr_waf_token or "awswaf").strip()
        token: Optional[str] = None
        if method == "awswaf":
            token = tr._fetch_waf_token_awswaf()
        elif method == "playwright":
            token = tr._fetch_waf_token_playwright()
        elif method:
            token = method
        if token:
            tr._set_waf_cookie(token)
            tr._waf_token = token

    def _initiate_login_sync(self) -> Dict[str, Any]:
        if TradeRepublicPytrService._pending_client is not None:
            return {
                "connected": False,
                "needs_code": True,
                "countdown": 30,
                "message": "已有进行中的登录，请在 Trade Republic App 输入验证码",
            }

        now = time.monotonic()
        elapsed = now - TradeRepublicPytrService._last_login_attempt_at
        if elapsed < _LOGIN_COOLDOWN_SEC:
            wait_sec = int(_LOGIN_COOLDOWN_SEC - elapsed) + 1
            raise TradeRepublicRateLimitError(
                f"登录请求过于频繁，请等待 {wait_sec} 秒后再试。"
            )

        tr = self._create_client()
        if tr.resume_websession():
            TradeRepublicPytrService._pending_client = None
            return {"connected": True, "needs_code": False}

        try:
            TradeRepublicPytrService._last_login_attempt_at = time.monotonic()
            countdown = tr.initiate_weblogin()
        except Exception as exc:
            self._raise_tr_http_error(exc)
        TradeRepublicPytrService._pending_client = tr
        return {
            "connected": False,
            "needs_code": True,
            "countdown": countdown,
            "message": "请在 Trade Republic App 查看推送验证码，或留空等待 SMS",
        }

    async def initiate_login(self) -> Dict[str, Any]:
        if not self.configured:
            raise RuntimeError("请先配置 TR_PHONE 和 TR_PIN")
        return await self._run(self._initiate_login_sync)

    def _complete_login_sync(self, code: str) -> None:
        tr = TradeRepublicPytrService._pending_client
        if tr is None:
            tr = self._create_client()
            if tr.resume_websession():
                return
            raise RuntimeError("登录会话已过期，请重新发起连接")

        try:
            tr.complete_weblogin(code.strip())
        except Exception as exc:
            self._raise_tr_http_error(exc)
        tr.save_websession()
        TradeRepublicPytrService._pending_client = None
        TradeRepublicPytrService._last_login_attempt_at = 0.0

    async def complete_login(self, code: str) -> None:
        await self._run(self._complete_login_sync, code)

    def _resend_login_sync(self) -> Dict[str, Any]:
        tr = TradeRepublicPytrService._pending_client
        if tr is None:
            raise RuntimeError("请先发起连接")
        try:
            self._ensure_waf_token(tr)
            tr.resend_weblogin()
            return {"message": "SMS 验证码已发送"}
        except Exception as exc:
            if _http_status(exc) != 405:
                self._raise_tr_http_error(exc)
            logger.warning("TR resend 405，尝试刷新 WAF 并重新发起登录: %s", exc)
            try:
                countdown = tr.initiate_weblogin()
                return {
                    "message": "验证码已重新发送（已刷新登录会话）",
                    "countdown": countdown,
                }
            except Exception as retry_exc:
                self._raise_tr_http_error(retry_exc)
        return {"message": "SMS 验证码已发送"}

    async def resend_login(self) -> Dict[str, Any]:
        return await self._run(self._resend_login_sync)

    async def _load_portfolio_resilient(self, tr) -> tuple[list, Any]:
        """拉取持仓：ticker 超时或无报价时用成本价 fallback，避免漏掉权证等衍生品。"""
        recv = 0
        positions: list = []
        cash = None

        await tr.compact_portfolio()
        recv += 1
        await tr.cash()
        recv += 1

        while recv > 0:
            sub_id, sub, resp = await tr.recv()
            if sub["type"] == "compactPortfolio":
                recv -= 1
                positions = list(resp.get("positions", []))
            elif sub["type"] == "cash":
                recv -= 1
                cash = resp
            await tr.unsubscribe(sub_id)

        detail_subs: dict = {}
        for pos in positions:
            sub_id = await tr.instrument_details(pos["instrumentId"])
            detail_subs[sub_id] = pos

        while detail_subs:
            sub_id, sub, resp = await tr.recv()
            if sub["type"] == "instrument":
                await tr.unsubscribe(sub_id)
                pos = detail_subs.pop(sub_id, None)
                if pos:
                    pos["name"] = resp.get("shortName") or resp.get("name") or pos["instrumentId"]
                    pos["exchangeIds"] = resp.get("exchangeIds") or []
            else:
                logger.debug("portfolio instrument recv: %s", sub.get("type"))

        ticker_subs: dict = {}
        for pos in positions:
            exchanges = pos.get("exchangeIds") or []
            if not exchanges:
                continue
            sub_id = await tr.ticker(pos["instrumentId"], exchange=exchanges[0])
            ticker_subs[sub_id] = pos

        per_ticker_timeout = max(8, 5 * max(len(ticker_subs), 1))
        while ticker_subs:
            try:
                sub_id, sub, resp = await asyncio.wait_for(tr.recv(), timeout=per_ticker_timeout)
            except asyncio.TimeoutError:
                logger.warning(
                    "Trade Republic ticker 超时，%d 个持仓将使用成本价估值",
                    len(ticker_subs),
                )
                break

            if sub["type"] == "ticker":
                await tr.unsubscribe(sub_id)
                pos = ticker_subs.pop(sub_id, None)
                if pos:
                    price = Decimal(str(resp["last"]["price"]))
                    size = Decimal(str(pos["netSize"]))
                    pos["price"] = price
                    pos["netValue"] = (price * size).quantize(Decimal("0.01"))
            else:
                logger.debug("portfolio ticker recv: %s", sub.get("type"))

        result: list = []
        for pos in positions:
            if pos.get("netValue") is not None:
                result.append(pos)
                continue
            try:
                avg = Decimal(str(pos["averageBuyIn"]))
                size = Decimal(str(pos["netSize"]))
                if size <= 0:
                    continue
                pos["price"] = avg
                pos["netValue"] = (avg * size).quantize(Decimal("0.01"))
                logger.info(
                    "持仓 %s (%s) 无实时报价，使用成本价 %s EUR",
                    pos.get("name"),
                    pos.get("instrumentId"),
                    pos["netValue"],
                )
                result.append(pos)
            except (KeyError, InvalidOperation):
                logger.warning("无法估值持仓: %s", pos.get("instrumentId"))

        await tr.close()
        return result, cash

    def _fetch_assets_sync(self) -> List[dict]:
        tr = self._create_client()
        if not tr.resume_websession():
            raise TradeRepublicAuthError(
                "Trade Republic 会话已失效，请在「管理 Trade Republic」中重新验证"
            )

        positions, cash = asyncio.run(self._load_portfolio_resilient(tr))

        assets: List[dict] = []
        api_positions: List[dict] = []

        name_counts: dict[str, int] = {}
        for pos in positions:
            pos_name = pos.get("name") or pos.get("instrumentId", "Unknown")
            name_counts[pos_name] = name_counts.get(pos_name, 0) + 1

        for pos in positions:
            net_value = pos.get("netValue")
            if net_value is None:
                try:
                    net_value = Decimal(str(pos["netSize"])) * Decimal(str(pos["averageBuyIn"]))
                except (KeyError, InvalidOperation):
                    continue
            else:
                net_value = Decimal(str(net_value))

            if net_value <= 0:
                continue

            name = pos.get("name") or pos.get("instrumentId", "Unknown")
            isin = pos.get("instrumentId", "")
            if isin and isin not in name:
                if "Optionsschein" in name or name_counts.get(name, 0) > 1:
                    name = f"{name} ({isin})"
            asset_type = AssetType.ETF if "ETF" in name.upper() else AssetType.STOCK

            try:
                qty = Decimal(str(pos.get("netSize", "0")))
                avg = Decimal(str(pos.get("averageBuyIn", "0")))
            except (InvalidOperation, TypeError):
                qty = Decimal("0")
                avg = Decimal("0")

            assets.append({
                "asset_type": asset_type,
                "name": name,
                "value": net_value.quantize(Decimal("0.01")),
                "currency": "EUR",
                "symbol": isin,
                "metadata": {
                    "provider": "pytr",
                    "isin": isin,
                    "quantity": str(qty),
                    "avg_cost": str(avg),
                },
            })
            if isin and qty > 0:
                api_positions.append({
                    "symbol": isin,
                    "name": name,
                    "quantity": qty,
                    "avg_cost": avg,
                    "market_value": net_value.quantize(Decimal("0.01")),
                    "currency": "EUR",
                })

        if cash:
            try:
                cash_amount = Decimal(str(cash[0]["amount"]))
                if cash_amount > 0:
                    currency = cash[0].get("currencyId", "EUR")
                    assets.append({
                        "asset_type": AssetType.CASH,
                        "name": "Trade Republic 现金",
                        "value": cash_amount.quantize(Decimal("0.01")),
                        "currency": currency,
                        "metadata": {"provider": "pytr"},
                    })
            except (KeyError, IndexError, InvalidOperation):
                logger.warning("无法解析 Trade Republic 现金余额")

        if not assets:
            raise RuntimeError("Trade Republic 返回空持仓，请确认账户中有资产")

        self._last_api_positions = api_positions
        return assets

    async def fetch_assets(self) -> List[dict]:
        return await self._run(self._fetch_assets_sync)

    async def fetch_portfolio(self) -> tuple[List[dict], List[dict]]:
        """返回 (normalized_assets, api_positions)。"""
        assets = await self._run(self._fetch_assets_sync)
        return assets, list(getattr(self, "_last_api_positions", []))

    @staticmethod
    def _valid_isin(value: Optional[str]) -> Optional[str]:
        if not value:
            return None
        sym = str(value).strip().upper()
        if _ISIN_RE.fullmatch(sym):
            return sym
        return PortfolioService._extract_isin_from_text(sym)

    @classmethod
    def _raw_event_text_parts(cls, raw: dict) -> List[str]:
        parts: List[str] = []
        for key in ("title", "subtitle", "icon"):
            val = raw.get(key)
            if val:
                parts.append(str(val))
        sections = (raw.get("details") or {}).get("sections") or []
        for section in sections:
            if not isinstance(section, dict):
                continue
            for key in ("title", "subtitle"):
                val = section.get(key)
                if val:
                    parts.append(str(val))
            data = section.get("data")
            if isinstance(data, dict):
                for val in data.values():
                    if isinstance(val, str):
                        parts.append(val)
            action = section.get("action")
            if isinstance(action, dict):
                payload = action.get("payload")
                if payload:
                    parts.append(str(payload))
        return parts

    @classmethod
    def _enrich_tax_refund_events(
        cls,
        raw_events: List[dict],
        events: List[Any],
    ) -> None:
        """pytr 对 TAX_REFUND 不填充 isin；从原始 timeline 事件补全后再导出 CSV。"""
        from pytr.event import Event, PPEventType

        for raw, event in zip(raw_events, events):
            if getattr(event, "event_type", None) != PPEventType.TAX_REFUND:
                continue
            if cls._valid_isin(getattr(event, "isin", None)):
                continue

            isin: Optional[str] = None
            try:
                isin = cls._valid_isin(Event._parse_isin(raw))
            except Exception:
                pass

            if not isin:
                isin = PortfolioService._extract_isin_from_text(
                    *cls._raw_event_text_parts(raw),
                    getattr(event, "note", None) or "",
                    getattr(event, "title", None) or "",
                )

            if not isin:
                continue

            event.isin = isin
            note = (getattr(event, "note", None) or "").strip()
            if not note or note.lower() in {"steuerkorrektur", "tax refund", "tax correction"}:
                subtitle = (raw.get("subtitle") or "").strip()
                if subtitle and subtitle.lower() not in {"steuerkorrektur", "tax refund", "tax correction"}:
                    event.note = subtitle
                elif raw.get("title"):
                    title = str(raw.get("title")).strip()
                    if title and title.lower() not in {"steuerkorrektur"}:
                        event.note = title

    @classmethod
    def _enrich_trade_events(
        cls,
        raw_events: List[dict],
        events: List[Any],
    ) -> None:
        """pytr 对衍生品 BUY/SELL 常不填 isin；从 timeline 事件补全后再导出 CSV。"""
        from pytr.event import Event, PPEventType

        for raw, event in zip(raw_events, events):
            if getattr(event, "event_type", None) not in (PPEventType.BUY, PPEventType.SELL):
                continue
            if cls._valid_isin(getattr(event, "isin", None)):
                continue

            isin: Optional[str] = None
            try:
                isin = cls._valid_isin(Event._parse_isin(raw))
            except Exception:
                pass

            if not isin:
                isin = cls._valid_isin(
                    PortfolioService._extract_isin_from_text(
                        *cls._raw_event_text_parts(raw),
                        getattr(event, "note", None) or "",
                        getattr(event, "title", None) or "",
                    )
                )

            if isin:
                event.isin = isin

    def _fetch_transaction_rows_sync(self) -> List[dict]:
        """通过 pytr timeline API 拉取全部交易历史（等同 pytr export_transactions）。"""
        import csv
        import io
        import tempfile
        from pathlib import Path

        from pytr.event import Event
        from pytr.timeline import Timeline
        from pytr.transactions import TransactionExporter

        tr = self._create_client()
        if not tr.resume_websession():
            raise TradeRepublicAuthError(
                "Trade Republic 会话已失效，请在「管理 Trade Republic」中重新验证"
            )

        with tempfile.TemporaryDirectory() as tmp:
            tl = Timeline(
                tr,
                Path(tmp),
                store_event_database=False,
                dump_raw_data=False,
            )
            asyncio.run(tl.tl_loop())
            raw_events = tl.events

        events = []
        parsed_raw: List[dict] = []
        for item in raw_events:
            try:
                events.append(Event.from_dict(item))
                parsed_raw.append(item)
            except Exception as exc:
                logger.debug("跳过无法解析的 TR 事件: %s", exc)

        self._enrich_tax_refund_events(parsed_raw, events)
        self._enrich_trade_events(parsed_raw, events)

        buf = io.StringIO()
        TransactionExporter(lang="en", date_with_time=True).export(buf, events, sort=True, format="csv")
        buf.seek(0)
        return list(csv.DictReader(buf, delimiter=";"))

    async def fetch_transaction_rows(self) -> List[dict]:
        return await self._run(self._fetch_transaction_rows_sync)

    async def fetch_transaction_rows_for_isin(self, isin: str) -> List[dict]:
        """从 TR timeline API 筛选单个 ISIN 的交易行。"""
        sym = isin.upper().strip()
        if not sym:
            return []
        rows = await self.fetch_transaction_rows()
        matched: List[dict] = []
        for row in rows:
            row_sym = PortfolioService._resolve_symbol_from_pytr_row(row)
            if row_sym == sym:
                matched.append(row)
        return matched

    @staticmethod
    def _normalize_ticker_price(raw: Any, instrument_name: str) -> Optional[Decimal]:
        if raw is None:
            return None
        try:
            price = Decimal(str(raw))
        except (InvalidOperation, TypeError, ValueError):
            return None
        if _BOND_NAME_PATTERN.search(instrument_name):
            price = price / 100
        return price.quantize(Decimal("0.0001"))

    async def _fetch_ticker_quote_once(self, tr, isin: str) -> Optional[dict]:
        """订阅单个 ISIN 的 ticker，返回 ask/bid/last 报价。"""
        detail_sub_id = await tr.instrument_details(isin)
        exchange: Optional[str] = None
        instrument_name = isin

        try:
            _, sub, resp = await asyncio.wait_for(tr.recv(), timeout=10)
            if sub["type"] == "instrument":
                await tr.unsubscribe(detail_sub_id)
                instrument_name = resp.get("shortName") or resp.get("name") or isin
                exchanges = resp.get("exchangeIds") or []
                exchange = exchanges[0] if exchanges else None
            else:
                await tr.unsubscribe(detail_sub_id)
                return None
        except asyncio.TimeoutError:
            await tr.unsubscribe(detail_sub_id)
            return None

        if not exchange:
            return None

        ticker_sub_id = await tr.ticker(isin, exchange=exchange)
        try:
            _, sub, resp = await asyncio.wait_for(tr.recv(), timeout=10)
            await tr.unsubscribe(ticker_sub_id)
            if sub["type"] != "ticker":
                return None
        except asyncio.TimeoutError:
            return None

        def pick(field: str) -> Optional[Decimal]:
            block = resp.get(field)
            raw = block.get("price") if isinstance(block, dict) else block
            return self._normalize_ticker_price(raw, instrument_name)

        ask_price = pick("ask")
        bid_price = pick("bid")
        last_price = pick("last")

        if ask_price is None and bid_price is None and last_price is None:
            return None

        return {
            "ask_price": ask_price,
            "bid_price": bid_price,
            "last_price": last_price,
            "exchange": exchange,
            "currency": "EUR",
        }

    async def _fetch_ticker_quote_with_client(self, tr, isin: str) -> Optional[dict]:
        try:
            return await self._fetch_ticker_quote_once(tr, isin)
        finally:
            await tr.close()

    def _fetch_ticker_quote_sync(self, isin: str) -> Optional[dict]:
        tr = self._create_client()
        if not tr.resume_websession():
            raise TradeRepublicAuthError(
                "Trade Republic 会话已失效，请在「管理 Trade Republic」中重新验证"
            )
        return asyncio.run(self._fetch_ticker_quote_with_client(tr, isin))

    def _fetch_ticker_quotes_batch_sync(self, isins: List[str]) -> Dict[str, dict]:
        tr = self._create_client()
        if not tr.resume_websession():
            raise TradeRepublicAuthError(
                "Trade Republic 会话已失效，请在「管理 Trade Republic」中重新验证"
            )

        async def _batch() -> Dict[str, dict]:
            out: Dict[str, dict] = {}
            try:
                for isin in isins:
                    sym = isin.upper().strip()
                    if not sym:
                        continue
                    quote = await self._fetch_ticker_quote_once(tr, sym)
                    if quote:
                        out[sym] = quote
            finally:
                await tr.close()
            return out

        return asyncio.run(_batch())

    async def fetch_ticker_quote(self, isin: str) -> Optional[dict]:
        """拉取 TR 实时 ticker（含 ask 价）；未连接或失败时返回 None。"""
        if not self.configured:
            return None
        try:
            return await self._run(self._fetch_ticker_quote_sync, isin.upper())
        except TradeRepublicAuthError:
            logger.info("Trade Republic 未连接，跳过 %s 实时报价", isin)
            return None
        except Exception as exc:
            logger.warning("拉取 Trade Republic ticker 失败 (%s): %s", isin, exc)
            return None

    async def fetch_ticker_quotes_batch(
        self, isins: List[str]
    ) -> Dict[str, dict]:
        """单次 WebSocket 会话批量拉取 TR 实时报价（EUR）。"""
        if not self.configured or not isins:
            return {}
        unique = list(dict.fromkeys(i.upper().strip() for i in isins if i))
        try:
            return await self._run(self._fetch_ticker_quotes_batch_sync, unique)
        except TradeRepublicAuthError:
            logger.info("Trade Republic 未连接，跳过批量实时报价")
            return {}
        except Exception as exc:
            logger.warning("Trade Republic 批量报价失败: %s", exc)
            return {}

    @staticmethod
    def _ts_to_iso(raw: Any) -> Optional[str]:
        if raw is None:
            return None
        try:
            ts = float(raw)
        except (TypeError, ValueError):
            return None
        if ts > 10_000_000_000:
            ts /= 1000.0
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()

    @staticmethod
    def _pick_price_from_bar(bar: Any) -> Optional[Decimal]:
        if isinstance(bar, (int, float, str)):
            try:
                return Decimal(str(bar)).quantize(Decimal("0.0001"))
            except InvalidOperation:
                return None
        if not isinstance(bar, dict):
            return None
        for key in ("ask", "a", "close", "c", "price", "last", "open", "o", "high", "h"):
            if key in bar and bar[key] is not None:
                try:
                    return Decimal(str(bar[key])).quantize(Decimal("0.0001"))
                except InvalidOperation:
                    continue
        return None

    @staticmethod
    def _bucket_chart_points(points: List[dict], bucket_minutes: int) -> List[dict]:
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

    @classmethod
    def parse_aggregate_history(cls, resp: Any) -> List[dict]:
        """解析 pytr aggregateHistory 响应为 [{recorded_at, price}, ...]。"""
        bars: List[tuple[Any, Any]] = []

        if isinstance(resp, list):
            for item in resp:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    bars.append((item[0], item[1]))
                elif isinstance(item, dict):
                    ts = item.get("time") or item.get("t") or item.get("timestamp")
                    price = cls._pick_price_from_bar(item)
                    if ts is not None and price is not None:
                        bars.append((ts, price))
        elif isinstance(resp, dict):
            nested = resp.get("aggregates") or resp.get("points") or resp.get("history") or resp.get("data")
            if nested is not None:
                return cls.parse_aggregate_history(nested)
            times = resp.get("time") or resp.get("times") or resp.get("t")
            asks = resp.get("ask") or resp.get("asks")
            closes = resp.get("close") or resp.get("closes") or resp.get("c") or resp.get("price")
            series = asks if isinstance(asks, list) and asks else closes
            if isinstance(times, list) and isinstance(series, list):
                for ts, px in zip(times, series):
                    bars.append((ts, px))
            else:
                for key in ("open", "high", "low", "close"):
                    series = resp.get(key)
                    if isinstance(series, list) and series:
                        if not times and isinstance(resp.get("time"), list):
                            times = resp["time"]
                        if times and len(times) == len(series):
                            for ts, px in zip(times, series):
                                bars.append((ts, px))
                        break

        points: List[dict] = []
        seen: set[str] = set()
        for ts, px in bars:
            iso = cls._ts_to_iso(ts)
            price = cls._pick_price_from_bar(px) if not isinstance(px, Decimal) else px
            if not iso or price is None:
                continue
            if iso in seen:
                continue
            seen.add(iso)
            points.append({"recorded_at": iso, "price": price})
        points.sort(key=lambda p: p["recorded_at"])
        return points

    @staticmethod
    def compute_ma50(prices: List[Decimal]) -> List[Optional[Decimal]]:
        out: List[Optional[Decimal]] = []
        for i in range(len(prices)):
            if i < 49:
                out.append(None)
            else:
                window = prices[i - 49 : i + 1]
                avg = sum(window, Decimal("0")) / Decimal("50")
                out.append(avg.quantize(Decimal("0.0001")))
        return out

    @classmethod
    def _deep_find_decimal(cls, obj: Any, keys: Tuple[str, ...]) -> Optional[Decimal]:
        if isinstance(obj, dict):
            for key in keys:
                if key in obj and obj[key] is not None:
                    try:
                        return Decimal(str(obj[key])).quantize(Decimal("0.01"))
                    except InvalidOperation:
                        pass
            for value in obj.values():
                found = cls._deep_find_decimal(value, keys)
                if found is not None:
                    return found
        elif isinstance(obj, list):
            for item in obj:
                found = cls._deep_find_decimal(item, keys)
                if found is not None:
                    return found
        return None

    @classmethod
    def parse_pe_from_stock_details(cls, resp: Any) -> Tuple[Optional[Decimal], Optional[Decimal]]:
        if not isinstance(resp, dict):
            return None, None
        pe = cls._deep_find_decimal(resp, _PE_KEYS)
        forward_pe = cls._deep_find_decimal(resp, _FORWARD_PE_KEYS)
        return pe, forward_pe

    async def _fetch_exchanges(self, tr, isin: str) -> List[str]:
        detail_sub_id = await tr.instrument_details(isin)
        try:
            _, sub, resp = await asyncio.wait_for(tr.recv(), timeout=10)
            await tr.unsubscribe(detail_sub_id)
            if sub["type"] != "instrument":
                return ["LSX"]
            exchanges = list(resp.get("exchangeIds") or [])
            if "LSX" in exchanges:
                return ["LSX"] + [e for e in exchanges if e != "LSX"]
            return exchanges or ["LSX"]
        except asyncio.TimeoutError:
            await tr.unsubscribe(detail_sub_id)
            return ["LSX"]

    @staticmethod
    def _ticker_field_price(ticker: dict, field: str) -> Optional[Decimal]:
        block = ticker.get(field)
        if isinstance(block, dict) and block.get("price") is not None:
            try:
                return Decimal(str(block["price"])).quantize(Decimal("0.0001"))
            except InvalidOperation:
                return None
        return None

    @classmethod
    def _perf_decimal(cls, perf: dict, key: str) -> Optional[Decimal]:
        if key not in perf or perf[key] is None:
            return None
        try:
            return Decimal(str(perf[key])).quantize(Decimal("0.0001"))
        except InvalidOperation:
            return None

    @classmethod
    def _build_chart_from_performance(
        cls,
        chart_range: str,
        perf: dict,
        ticker: dict,
    ) -> Tuple[List[dict], Optional[Decimal], Optional[Decimal]]:
        """用 TR performance + ticker 构建近似走势（aggregateHistory 已不可用）。"""
        now = datetime.now(timezone.utc)
        last = (
            cls._ticker_field_price(ticker, "last")
            or cls._ticker_field_price(ticker, "bid")
            or cls._ticker_field_price(ticker, "ask")
        )
        if last is None:
            return [], None, None

        raw_points: List[tuple[datetime, Decimal]] = []

        if chart_range == "1d":
            day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            open_p = cls._ticker_field_price(ticker, "open") or cls._ticker_field_price(
                ticker, "pre"
            )
            if open_p is not None:
                raw_points.append((day_start, open_p))
            low_p = cls._perf_decimal(perf, "low_1d")
            high_p = cls._perf_decimal(perf, "high_1d")
            mid = day_start + (now - day_start) / 2
            if low_p is not None:
                raw_points.append((day_start + timedelta(hours=4), low_p))
            if high_p is not None:
                raw_points.append((mid, high_p))
            raw_points.append((now, last))
            ref = open_p or low_p or last
        else:
            ref = None
            for key in PERF_REF_BY_RANGE.get(chart_range, ()):
                ref = cls._perf_decimal(perf, key)
                if ref is not None:
                    break
            if ref is None:
                ref = last
            lookback = RANGE_LOOKBACK_DAYS.get(chart_range, 365)
            start = now - timedelta(days=lookback)
            raw_points = [(start, ref), (now, last)]

        # 去重并排序
        raw_points.sort(key=lambda x: x[0])
        deduped: List[tuple[datetime, Decimal]] = []
        for ts, px in raw_points:
            if deduped and deduped[-1][1] == px:
                continue
            deduped.append((ts, px))

        prices = [px for _, px in deduped]
        ma50 = cls.compute_ma50(prices)
        points = [
            {
                "recorded_at": ts.isoformat(),
                "price": px,
                "ma50": ma50[i],
            }
            for i, (ts, px) in enumerate(deduped)
        ]

        ref_price = ref if chart_range == "1d" else (deduped[0][1] if deduped else last)
        return points, last, ref_price

    async def _recv_subscription(
        self, tr, sub_id: int, expected_type: str, timeout: float = 15
    ) -> Optional[dict]:
        from pytr.api import TradeRepublicError

        try:
            _, sub, resp = await asyncio.wait_for(tr.recv(), timeout=timeout)
            if sub.get("type") == expected_type:
                return resp
        except TradeRepublicError as exc:
            logger.debug("TR subscription %s 失败: %s", expected_type, exc)
        except asyncio.TimeoutError:
            logger.debug("TR subscription %s 超时", expected_type)
        finally:
            try:
                await tr.unsubscribe(sub_id)
            except Exception:
                pass
        return None

    async def _fetch_aggregate_history_points(
        self,
        tr,
        isin: str,
        exchange: str,
        chart_range: str,
    ) -> List[dict]:
        cfg = TR_CHART_CONFIG.get(chart_range)
        if not cfg:
            return []
        timeframe, resolution_ms, bucket_minutes, _ = cfg
        hist_sub = await tr.performance_history(
            isin, timeframe, exchange=exchange, resolution=resolution_ms
        )
        hist_resp = await self._recv_subscription(
            tr, hist_sub, "aggregateHistory", timeout=25
        )
        if not hist_resp:
            return []
        points = self.parse_aggregate_history(hist_resp)
        if not points:
            return []
        prices = [p["price"] for p in points]
        ma50_list = self.compute_ma50(prices)
        for i, ma in enumerate(ma50_list):
            if i < len(points):
                points[i]["ma50"] = ma
        return self._bucket_chart_points(points, bucket_minutes)

    async def _fetch_instrument_chart_once(
        self, tr, isin: str, chart_range: str
    ) -> dict:
        sym = isin.upper()
        exchanges = await self._fetch_exchanges(tr, sym)
        exchange = exchanges[0]
        _, _, _, bucket_label = TR_CHART_CONFIG.get(
            chart_range, ("1d", 600_000, 10, "每 10 分钟")
        )

        perf: dict = {}
        ticker: dict = {}
        points: List[dict] = []
        used_aggregate = False
        for ex in exchanges:
            perf_sub = await tr.performance(sym, exchange=ex)
            perf_resp = await self._recv_subscription(tr, perf_sub, "performance")
            tick_sub = await tr.ticker(sym, exchange=ex)
            tick_resp = await self._recv_subscription(tr, tick_sub, "ticker")
            if perf_resp:
                perf = perf_resp
            if tick_resp:
                ticker = tick_resp
                exchange = ex
            agg = await self._fetch_aggregate_history_points(tr, sym, ex, chart_range)
            if len(agg) > len(points):
                points = agg
                exchange = ex
                used_aggregate = len(agg) > 0
            if perf and ticker and points:
                break

        current_price = None
        ref_price = None
        if points and used_aggregate:
            current_price = points[-1]["price"]
            ref_price = points[0]["price"]
            if chart_range == "1d":
                open_p = self._ticker_field_price(ticker, "open") or self._ticker_field_price(
                    ticker, "pre"
                )
                if open_p is not None:
                    ref_price = open_p
        elif not points:
            points, current_price, ref_price = self._build_chart_from_performance(
                chart_range, perf, ticker
            )
        elif points:
            current_price = points[-1]["price"]
            ref_price = points[0]["price"]

        pe_ratio: Optional[Decimal] = None
        forward_pe: Optional[Decimal] = None
        details_sub = await tr.stock_details(sym)
        sd_resp = await self._recv_subscription(tr, details_sub, "stockDetails", timeout=10)
        if sd_resp:
            pe_ratio, forward_pe = self.parse_pe_from_stock_details(sd_resp)

        change_amount: Optional[Decimal] = None
        change_pct: Optional[Decimal] = None
        if current_price is not None and ref_price is not None and ref_price != 0:
            change_amount = (current_price - ref_price).quantize(Decimal("0.01"))
            change_pct = (change_amount / ref_price * Decimal("100")).quantize(Decimal("0.01"))

        chart_note = None
        if points:
            if used_aggregate:
                chart_note = (
                    f"Trade Republic aggregateHistory（{bucket_label} · Ask/卖出价），"
                    f"共 {len(points)} 个点位。"
                )
            else:
                chart_note = (
                    "TR aggregateHistory 不可用，当前为 performance 参考折线（Ask/Last）。"
                )
        else:
            chart_note = "无法从 TR 获取走势数据，请确认已连接 Trade Republic。"

        return {
            "symbol": sym,
            "range": chart_range,
            "range_label": CHART_RANGE_LABELS.get(chart_range, chart_range),
            "exchange": exchange,
            "current_price": current_price,
            "change_amount": change_amount,
            "change_pct": change_pct,
            "pe_ratio": pe_ratio,
            "forward_pe": forward_pe,
            "points": points,
            "chart_note": chart_note,
            "error": None if points else "无法获取 TR 报价（aggregateHistory / ticker 无数据）",
        }

    async def _fetch_instrument_chart_with_client(self, tr, isin: str, chart_range: str) -> dict:
        try:
            return await self._fetch_instrument_chart_once(tr, isin, chart_range)
        finally:
            await tr.close()

    def _fetch_instrument_chart_sync(self, isin: str, chart_range: str) -> dict:
        tr = self._create_client()
        if not tr.resume_websession():
            raise TradeRepublicAuthError(
                "Trade Republic 会话已失效，请在「管理 Trade Republic」中重新验证"
            )
        return asyncio.run(self._fetch_instrument_chart_with_client(tr, isin, chart_range))

    async def fetch_instrument_chart(self, isin: str, chart_range: str = "1d") -> dict:
        """拉取 TR 官方历史走势 + MA50 + PE（若 API 返回）。"""
        if chart_range not in CHART_RANGE_LABELS:
            raise ValueError(f"不支持的周期: {chart_range}")
        if not self.configured:
            return {
                "symbol": isin.upper(),
                "range": chart_range,
                "range_label": CHART_RANGE_LABELS.get(chart_range, chart_range),
                "current_price": None,
                "change_amount": None,
                "change_pct": None,
                "pe_ratio": None,
                "forward_pe": None,
                "points": [],
                "error": "未配置 TR 登录，请在设置中连接 Trade Republic",
            }
        try:
            return await self._run(self._fetch_instrument_chart_sync, isin.upper(), chart_range)
        except TradeRepublicAuthError as exc:
            return {
                "symbol": isin.upper(),
                "range": chart_range,
                "range_label": CHART_RANGE_LABELS.get(chart_range, chart_range),
                "current_price": None,
                "change_amount": None,
                "change_pct": None,
                "pe_ratio": None,
                "forward_pe": None,
                "points": [],
                "error": str(exc),
            }
        except Exception as exc:
            logger.warning("拉取 %s 走势失败 (%s): %s", isin, chart_range, exc)
            return {
                "symbol": isin.upper(),
                "range": chart_range,
                "range_label": CHART_RANGE_LABELS.get(chart_range, chart_range),
                "current_price": None,
                "change_amount": None,
                "change_pct": None,
                "pe_ratio": None,
                "forward_pe": None,
                "points": [],
                "error": f"拉取走势失败: {exc}",
            }

    async def fetch_stock_details(self, isin: str) -> dict:
        """拉取 stockDetails 并解析 PE / 动态 PE。"""
        empty = {"pe_ratio": None, "forward_pe": None, "error": None}
        if not self.configured:
            return {**empty, "error": "未配置 TR 登录"}
        try:
            data = await self._run(self._fetch_stock_details_sync, isin.upper())
            return data
        except TradeRepublicAuthError as exc:
            return {**empty, "error": str(exc)}
        except Exception as exc:
            logger.warning("拉取 %s stockDetails 失败: %s", isin, exc)
            return {**empty, "error": str(exc)}

    def _fetch_stock_details_sync(self, isin: str) -> dict:
        tr = self._create_client()
        if not tr.resume_websession():
            raise TradeRepublicAuthError(
                "Trade Republic 会话已失效，请在「管理 Trade Republic」中重新验证"
            )

        async def _once() -> dict:
            details_sub_id = await tr.stock_details(isin)
            try:
                _, sub, resp = await asyncio.wait_for(tr.recv(), timeout=10)
                await tr.unsubscribe(details_sub_id)
                if sub["type"] != "stockDetails":
                    return {"pe_ratio": None, "forward_pe": None, "error": None}
                pe, fpe = TradeRepublicPytrService.parse_pe_from_stock_details(resp)
                return {"pe_ratio": pe, "forward_pe": fpe, "error": None}
            except asyncio.TimeoutError:
                await tr.unsubscribe(details_sub_id)
                return {"pe_ratio": None, "forward_pe": None, "error": "stockDetails 超时"}
            finally:
                await tr.close()

        return asyncio.run(_once())
