"""Deutsche Bank PSD2 集成 — 银行账户余额与交易。"""

import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.integrations.base import BaseIntegration
from app.models import AssetSource, AssetType, OAuthToken
from app.services.asset_service import AssetService

logger = logging.getLogger(__name__)


class DeutscheBankPSD2Integration(BaseIntegration):
    """通过 PSD2 接口同步 Deutsche Bank 账户数据。"""

    source = AssetSource.DEUTSCHE_BANK

    def __init__(self, db: AsyncSession):
        super().__init__(db)
        self.settings = get_settings()
        self.asset_service = AssetService(db)

    async def is_configured(self) -> bool:
        return self.settings.psd2_db_configured

    async def _get_token(self) -> Optional[str]:
        """获取有效的 OAuth 访问令牌。"""
        stmt = select(OAuthToken).where(OAuthToken.provider == "deutsche_bank_psd2")
        result = await self.db.execute(stmt)
        token_record = result.scalar_one_or_none()

        if not token_record:
            logger.warning("Deutsche Bank PSD2: 未找到 OAuth 令牌，请先完成授权")
            return None

        if token_record.expires_at and token_record.expires_at < datetime.now(timezone.utc):
            if token_record.refresh_token:
                return await self._refresh_token(token_record)
            logger.warning("Deutsche Bank PSD2: 令牌已过期且无 refresh token")
            return None

        return token_record.access_token

    async def _refresh_token(self, token_record: OAuthToken) -> Optional[str]:
        """刷新 OAuth 令牌。"""
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    self.settings.psd2_db_token_url,
                    data={
                        "grant_type": "refresh_token",
                        "refresh_token": token_record.refresh_token,
                        "client_id": self.settings.psd2_db_client_id,
                        "client_secret": self.settings.psd2_db_client_secret,
                    },
                )
                response.raise_for_status()
                data = response.json()

            token_record.access_token = data["access_token"]
            if "refresh_token" in data:
                token_record.refresh_token = data["refresh_token"]
            token_record.updated_at = datetime.now(timezone.utc)
            await self.db.flush()
            return token_record.access_token
        except Exception as e:
            logger.error("Deutsche Bank PSD2 令牌刷新失败: %s", e)
            return None

    async def fetch_accounts(self) -> List[dict]:
        """从 PSD2 API 获取账户列表及余额。"""
        token = await self._get_token()
        if not token:
            return []

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                self.settings.psd2_db_accounts_url,
                headers={"Authorization": f"Bearer {token}"},
            )
            response.raise_for_status()
            data = response.json()

        accounts = data.get("accounts", data) if isinstance(data, dict) else data
        return accounts if isinstance(accounts, list) else []

    async def fetch_assets(self) -> List[dict]:
        """拉取 Deutsche Bank 账户余额并转为归一化格式。"""
        accounts = await self.fetch_accounts()
        assets: List[dict] = []

        for account in accounts:
            balance_data = account.get("balances", [{}])
            balance = balance_data[0] if balance_data else account
            amount = balance.get("balanceAmount", balance.get("amount", {}))

            value = Decimal(str(amount.get("amount", "0")))
            currency = amount.get("currency", "EUR")
            name = account.get("name", account.get("product", "Deutsche Bank 账户"))
            iban = account.get("iban", account.get("resourceId", ""))

            if value != 0:
                assets.append({
                    "asset_type": AssetType.CASH,
                    "name": name,
                    "value": value,
                    "currency": currency,
                    "symbol": iban[-4:] if iban else None,
                    "metadata": {"iban": iban, "provider": "deutsche_bank_psd2"},
                })

        return assets

    async def sync(self) -> int:
        """同步 Deutsche Bank 账户数据。"""
        if not await self.is_configured():
            raise RuntimeError("Deutsche Bank PSD2 未配置，请设置环境变量")

        assets = await self.fetch_assets()
        await self.asset_service.replace_source_assets(self.source, assets)
        return len(assets)

    def get_authorization_url(self) -> str:
        """生成 PSD2 OAuth 授权 URL。"""
        params = (
            f"client_id={self.settings.psd2_db_client_id}"
            f"&redirect_uri={self.settings.psd2_db_redirect_uri}"
            f"&response_type=code"
            f"&scope=accounts"
        )
        return f"{self.settings.psd2_db_token_url.replace('/token', '/authorize')}?{params}"
