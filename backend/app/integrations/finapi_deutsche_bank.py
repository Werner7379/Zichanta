"""FinAPI 集成 — 通过 finAPI 聚合连接德意志银行。"""

import logging
from decimal import Decimal
from typing import List

from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.base import BaseIntegration
from app.models import AssetSource, AssetType
from app.services.asset_service import AssetService
from app.services.finapi_service import FinAPIService

logger = logging.getLogger(__name__)


class FinAPIDeutscheBankIntegration(BaseIntegration):
    """使用 finAPI Web Form 连接并同步德意志银行资产。"""

    source = AssetSource.DEUTSCHE_BANK

    def __init__(self, db: AsyncSession):
        super().__init__(db)
        self.finapi = FinAPIService(db)
        self.asset_service = AssetService(db)

    async def is_configured(self) -> bool:
        return self.finapi.configured

    async def fetch_assets(self) -> List[dict]:
        """从 finAPI 拉取账户余额并转为归一化格式。"""
        accounts = await self.finapi.fetch_accounts()
        assets: List[dict] = []

        for acc in accounts:
            balance = acc.get("balance") or 0
            value = Decimal(str(balance))
            if value == 0 and not acc.get("iban"):
                continue

            currency = acc.get("accountCurrency") or "EUR"
            name = acc.get("accountName") or acc.get("accountType") or "银行账户"
            iban = acc.get("iban", "")

            assets.append({
                "asset_type": AssetType.CASH,
                "name": name,
                "value": value,
                "currency": currency,
                "symbol": iban[-4:] if iban else None,
                "metadata": {
                    "provider": "finapi",
                    "iban": iban,
                    "account_id": acc.get("id"),
                    "bank_name": acc.get("bankName"),
                },
            })

        return assets

    async def sync(self) -> int:
        """同步 finAPI 德银账户数据。"""
        if not self.finapi.configured:
            raise RuntimeError("FinAPI 未配置，请设置 FINAPI_CLIENT_ID 和 FINAPI_CLIENT_SECRET")

        assets = await self.fetch_assets()
        if not assets:
            raise RuntimeError(
                "尚未连接德意志银行。请先调用 POST /api/v1/integrations/finapi/connect 完成银行授权"
            )

        await self.asset_service.replace_source_assets(self.source, assets)
        return len(assets)
