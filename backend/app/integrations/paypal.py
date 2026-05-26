"""PayPal API 集成 — 余额与交易。"""

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, List, Optional, Tuple

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.integrations.base import BaseIntegration
from app.models import AssetSource, AssetType, PortfolioTransaction, TransactionType
from app.services.asset_service import AssetService
from app.services.settings_service import EffectiveSettings

logger = logging.getLogger(__name__)

PAYPAL_TRANSACTION_SEARCH_GUIDE = (
    "请在 developer.paypal.com → 我的应用与凭证 → 选择 REST 应用 → "
    "沙盒或正式 → 勾选「Transaction Search」→ 保存。"
    "（后台没有单独的 List Balances 选项，这是正常的。）"
    "新权限最多约 9 小时生效。"
)

PAYPAL_BALANCE_NOT_AVAILABLE = (
    "PayPal 交易查询已连通，但余额接口返回 404（资源不存在）。"
    "沙盒环境通常无法读取余额；若要自动同步真实余额，请改用正式(Live)环境的 "
    "Client ID / Secret，并设置 PAYPAL_MODE=live。"
    "也可在「管理自定义类目」中手动录入 PayPal 余额。"
)

REPORTING_SCOPES = (
    "https://uri.paypal.com/services/reporting/balances/read "
    "https://uri.paypal.com/services/reporting/search/read"
)

SEARCH_SCOPE = "https://uri.paypal.com/services/reporting/search/read"
BALANCES_SCOPE = "https://uri.paypal.com/services/reporting/balances/read"

MAX_WINDOW_DAYS = 31
MAX_PAGE_SIZE = 500


class PayPalApiError(RuntimeError):
    """PayPal API 调用失败。"""

    def __init__(self, message: str, *, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code


class PayPalIntegration(BaseIntegration):
    """通过 PayPal REST API 同步账户余额与交易历史。"""

    source = AssetSource.PAYPAL

    def __init__(self, db: AsyncSession):
        super().__init__(db)
        self._effective: Optional[EffectiveSettings] = None
        self.asset_service = AssetService(db)
        self._access_token: Optional[str] = None
        self._token_scope: str = ""
        self.last_transactions_synced: int = 0

    async def _load_settings(self) -> EffectiveSettings:
        self._effective = await EffectiveSettings.load(self.db)
        return self._effective

    @property
    def settings(self) -> EffectiveSettings:
        return self._effective or EffectiveSettings.from_env()

    async def is_configured(self) -> bool:
        await self._load_settings()
        return self.settings.paypal_configured

    def _should_skip_sandbox(self) -> bool:
        return (
            self.settings.paypal_mode.lower() == "sandbox"
            and not self.settings.paypal_sync_sandbox
        )

    def _has_scope(self, scope: str) -> bool:
        return scope in self._token_scope.split()

    async def _authenticate(self) -> str:
        """获取 PayPal OAuth2 访问令牌。"""
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{self.settings.paypal_base_url}/v1/oauth2/token",
                auth=(self.settings.paypal_client_id, self.settings.paypal_client_secret),
                data={
                    "grant_type": "client_credentials",
                    "scope": REPORTING_SCOPES,
                },
                headers={"Accept-Language": "en_US"},
            )
            response.raise_for_status()
            data = response.json()

        self._access_token = data["access_token"]
        self._token_scope = data.get("scope", "")
        return self._access_token

    async def _get_headers(self) -> dict:
        token = self._access_token or await self._authenticate()
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept-Language": "en_US",
        }

    async def _probe_transaction_search(self) -> bool:
        """验证 Transaction Search 权限是否可用。"""
        if not self._has_scope(SEARCH_SCOPE):
            return False

        headers = await self._get_headers()
        now = datetime.now(timezone.utc)
        params = {
            "start_date": (now - timedelta(days=7)).strftime("%Y-%m-%dT00:00:00Z"),
            "end_date": now.strftime("%Y-%m-%dT23:59:59Z"),
            "fields": "all",
            "page_size": "1",
            "page": "1",
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                f"{self.settings.paypal_base_url}/v1/reporting/transactions",
                headers=headers,
                params=params,
            )
        return response.status_code == 200

    async def fetch_balance(self) -> List[dict]:
        """获取 PayPal 各币种余额。"""
        headers = await self._get_headers()
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                f"{self.settings.paypal_base_url}/v1/reporting/balances",
                headers=headers,
            )

        if response.status_code == 403:
            raise PayPalApiError(
                f"PayPal 返回 403，尚未开启 Transaction Search 权限。{PAYPAL_TRANSACTION_SEARCH_GUIDE}",
                status_code=403,
            )
        if response.status_code == 404:
            raise PayPalApiError(PAYPAL_BALANCE_NOT_AVAILABLE, status_code=404)
        if response.is_error:
            raise PayPalApiError(
                f"PayPal API 错误 ({response.status_code}): {response.text[:200]}",
                status_code=response.status_code,
            )

        data = response.json()
        balances = data.get("balances")
        if balances is not None:
            return balances

        single = data.get("balance")
        return [single] if single else []

    async def fetch_transactions(
        self,
        start: datetime,
        end: datetime,
    ) -> List[dict]:
        """分页拉取指定时间范围内的 PayPal 交易（按 31 天窗口分段）。"""
        if not self._has_scope(SEARCH_SCOPE):
            raise PayPalApiError(
                f"尚未获得 Transaction Search 权限。{PAYPAL_TRANSACTION_SEARCH_GUIDE}",
                status_code=403,
            )

        headers = await self._get_headers()
        all_details: List[dict] = []
        cursor = start.astimezone(timezone.utc)

        while cursor < end:
            window_end = min(cursor + timedelta(days=MAX_WINDOW_DAYS), end)
            page = 1

            while True:
                params = {
                    "start_date": cursor.strftime("%Y-%m-%dT00:00:00Z"),
                    "end_date": window_end.strftime("%Y-%m-%dT23:59:59Z"),
                    "fields": "transaction_info,payer_info",
                    "page_size": str(MAX_PAGE_SIZE),
                    "page": str(page),
                    "balance_affecting_records_only": "Y",
                }
                async with httpx.AsyncClient(timeout=60.0) as client:
                    response = await client.get(
                        f"{self.settings.paypal_base_url}/v1/reporting/transactions",
                        headers=headers,
                        params=params,
                    )

                if response.status_code == 403:
                    raise PayPalApiError(
                        f"PayPal 返回 403，尚未开启 Transaction Search 权限。{PAYPAL_TRANSACTION_SEARCH_GUIDE}",
                        status_code=403,
                    )
                if response.is_error:
                    raise PayPalApiError(
                        f"PayPal 交易 API 错误 ({response.status_code}): {response.text[:200]}",
                        status_code=response.status_code,
                    )

                data = response.json()
                details = data.get("transaction_details") or []
                all_details.extend(details)

                total_pages = int(data.get("total_pages") or 1)
                if page >= total_pages:
                    break
                page += 1

            cursor = window_end

        return all_details

    async def import_transactions(
        self,
        lookback_days: Optional[int] = None,
    ) -> Tuple[int, int, List[str]]:
        """从 PayPal API 拉取交易并写入 portfolio_transactions。"""
        if not self.settings.paypal_sync_transactions:
            return 0, 0, []

        if self._should_skip_sandbox():
            logger.info("PayPal 沙盒模式：跳过交易同步")
            return 0, 0, []

        await self._authenticate()
        if not await self._probe_transaction_search():
            return 0, 0, ["Transaction Search API 不可用，请检查开发者后台权限"]

        days = lookback_days or self.settings.paypal_transaction_lookback_days
        days = max(1, min(days, 1095))
        end = datetime.now(timezone.utc)
        lookback_start = end - timedelta(days=days)
        configured_start = datetime.fromisoformat(
            self.settings.paypal_transaction_start_date
        ).replace(tzinfo=timezone.utc)
        start = max(lookback_start, configured_start)
        if start >= end:
            return 0, 0, ["PayPal 交易起始日晚于当前时间"]

        try:
            raw_items = await self.fetch_transactions(start, end)
        except PayPalApiError as exc:
            return 0, 0, [str(exc)]

        imported = 0
        skipped = 0
        errors: List[str] = []

        for item in raw_items:
            try:
                parsed = self._parse_transaction(item)
                if parsed is None:
                    skipped += 1
                    continue

                external_id = parsed.pop("external_id")
                existing = (
                    await self.db.execute(
                        select(PortfolioTransaction).where(
                            PortfolioTransaction.source == AssetSource.PAYPAL,
                            PortfolioTransaction.external_id == external_id,
                        )
                    )
                ).scalar_one_or_none()
                if existing:
                    skipped += 1
                    continue

                self.db.add(
                    PortfolioTransaction(
                        source=AssetSource.PAYPAL,
                        external_id=external_id,
                        **parsed,
                    )
                )
                imported += 1
            except Exception as exc:
                errors.append(str(exc))

        if imported > 0:
            await self.db.flush()

        logger.info(
            "PayPal 交易同步完成：新增 %s 条，跳过 %s 条（回溯 %s 天）",
            imported,
            skipped,
            days,
        )
        return imported, skipped, errors

    @staticmethod
    def _parse_transaction(item: dict) -> Optional[dict]:
        """将 PayPal Transaction Search 响应转为 portfolio_transactions 字段。"""
        info = item.get("transaction_info") or {}
        if info.get("transaction_status") != "S":
            return None

        tx_id = info.get("transaction_id")
        if not tx_id:
            return None

        amount_info = info.get("transaction_amount") or {}
        currency = (amount_info.get("currency_code") or "EUR").upper()[:3]
        gross = PayPalIntegration._parse_decimal(amount_info.get("value"))
        fee_info = info.get("fee_amount") or {}
        fee = PayPalIntegration._parse_decimal(fee_info.get("value")) if fee_info else Decimal("0")
        net = (gross + fee).quantize(Decimal("0.01"))
        if net == 0:
            return None

        executed_at = PayPalIntegration._parse_paypal_datetime(
            info.get("transaction_initiation_date")
            or info.get("transaction_updated_date")
        )
        if executed_at is None:
            return None

        subject = (info.get("transaction_subject") or "").strip()
        payer = item.get("payer_info") or {}
        payer_name = (
            (payer.get("payer_name") or {}).get("alternate_full_name")
            or payer.get("email_address")
            or ""
        ).strip()
        event_code = (info.get("transaction_event_code") or "").strip()
        name = subject or payer_name or event_code or "PayPal 交易"

        tx_type = TransactionType.DEPOSIT if net > 0 else TransactionType.WITHDRAWAL
        total = abs(net)

        return {
            "symbol": currency,
            "name": name[:255],
            "transaction_type": tx_type,
            "quantity": Decimal("1"),
            "price": total,
            "total_amount": total,
            "currency": currency,
            "fees": abs(fee) if fee < 0 else Decimal("0"),
            "executed_at": executed_at,
            "external_id": tx_id,
        }

    @staticmethod
    def _parse_decimal(value: Any) -> Decimal:
        if value is None or value == "":
            return Decimal("0")
        try:
            return Decimal(str(value))
        except (InvalidOperation, ValueError):
            return Decimal("0")

    @staticmethod
    def _parse_paypal_datetime(value: Optional[str]) -> Optional[datetime]:
        if not value:
            return None
        normalized = value.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(normalized)
        except ValueError:
            return None
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    async def fetch_assets(self) -> List[dict]:
        """拉取 PayPal 余额并转为归一化格式。"""
        if self._should_skip_sandbox():
            logger.info(
                "PayPal 沙盒模式：跳过余额同步（沙盒返回的是测试资金，非真实余额）。"
                "正式账户请设置 PAYPAL_MODE=live；若需在沙盒测试可设 PAYPAL_SYNC_SANDBOX=true"
            )
            return []

        balances = await self.fetch_balance()
        assets: List[dict] = []

        for bal in balances:
            total = bal.get("total_balance") or bal.get("available_balance") or {}
            value = Decimal(str(total.get("value", "0")))
            currency = total.get("currency_code", "EUR")

            assets.append({
                "asset_type": AssetType.CASH,
                "name": f"PayPal 余额 ({currency})",
                "value": value,
                "currency": currency,
                "metadata": {"provider": "paypal"},
            })

        return assets

    async def _count_transactions(self) -> int:
        result = await self.db.execute(
            select(func.count())
            .select_from(PortfolioTransaction)
            .where(PortfolioTransaction.source == AssetSource.PAYPAL)
        )
        return int(result.scalar_one())

    async def check_status(self) -> dict[str, Any]:
        """检查 PayPal 配置与 API 权限。"""
        await self._load_settings()
        transaction_count = await self._count_transactions()

        if not await self.is_configured():
            return {
                "configured": False,
                "authorized": False,
                "transaction_search_enabled": False,
                "balance_api_available": False,
                "mode": self.settings.paypal_mode,
                "transaction_count": transaction_count,
                "sync_transactions": self.settings.paypal_sync_transactions,
                "message": "请设置 PAYPAL_CLIENT_ID 和 PAYPAL_CLIENT_SECRET",
            }

        try:
            await self._authenticate()
            transaction_search_enabled = await self._probe_transaction_search()
            balance_api_available = False
            balance_count = 0
            message = ""

            if not self._has_scope(SEARCH_SCOPE):
                message = (
                    f"尚未获得 Transaction Search 权限。{PAYPAL_TRANSACTION_SEARCH_GUIDE}"
                )
            elif not transaction_search_enabled:
                message = (
                    "已请求 Transaction Search，但 API 仍不可用；"
                    "若刚勾选权限，请等待最多 9 小时后重试。"
                )
            else:
                try:
                    balances = await self.fetch_balance()
                    balance_api_available = True
                    balance_count = len(balances)
                    message = "PayPal 连接正常，可同步余额与交易历史"
                except PayPalApiError as exc:
                    if exc.status_code == 404:
                        message = (
                            f"{exc} "
                            "交易历史仍可通过 Transaction Search 同步。"
                        )
                    else:
                        raise

            return {
                "configured": True,
                "authorized": transaction_search_enabled,
                "transaction_search_enabled": transaction_search_enabled,
                "balance_api_available": balance_api_available,
                "mode": self.settings.paypal_mode,
                "token_scope": self._token_scope,
                "balance_count": balance_count,
                "transaction_count": transaction_count,
                "sync_transactions": self.settings.paypal_sync_transactions,
                "lookback_days": self.settings.paypal_transaction_lookback_days,
                "start_date": self.settings.paypal_transaction_start_date,
                "message": message,
                "setup_guide": PAYPAL_TRANSACTION_SEARCH_GUIDE,
            }
        except PayPalApiError as exc:
            return {
                "configured": True,
                "authorized": False,
                "transaction_search_enabled": self._has_scope(SEARCH_SCOPE),
                "balance_api_available": False,
                "mode": self.settings.paypal_mode,
                "token_scope": self._token_scope,
                "transaction_count": transaction_count,
                "sync_transactions": self.settings.paypal_sync_transactions,
                "message": str(exc),
                "setup_guide": PAYPAL_TRANSACTION_SEARCH_GUIDE,
            }
        except httpx.HTTPError as exc:
            return {
                "configured": True,
                "authorized": False,
                "transaction_search_enabled": False,
                "balance_api_available": False,
                "mode": self.settings.paypal_mode,
                "transaction_count": transaction_count,
                "sync_transactions": self.settings.paypal_sync_transactions,
                "message": f"无法连接 PayPal: {exc}",
            }

    async def sync(self) -> int:
        """同步 PayPal 余额与交易历史。"""
        if not await self.is_configured():
            raise RuntimeError("PayPal 未配置，请设置 PAYPAL_CLIENT_ID 和 PAYPAL_CLIENT_SECRET")

        self.last_transactions_synced = 0
        assets: List[dict] = []

        if not self._should_skip_sandbox():
            try:
                assets = await self.fetch_assets()
            except PayPalApiError as exc:
                if exc.status_code != 404:
                    raise
                logger.warning("PayPal 余额不可用，继续同步交易: %s", exc)

        await self.asset_service.replace_source_assets(self.source, assets)

        imported, _, tx_errors = await self.import_transactions()
        self.last_transactions_synced = imported
        if tx_errors:
            logger.warning("PayPal 交易同步部分失败: %s", "; ".join(tx_errors[:3]))

        from app.services.transaction_dedupe_service import TransactionDedupeService

        removed, _ = await TransactionDedupeService(self.db).dedupe_source(AssetSource.PAYPAL)
        if removed:
            logger.info("PayPal 自动去重：删除 %s 条重复", removed)

        return len(assets)
