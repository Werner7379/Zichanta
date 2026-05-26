"""德意志银行手动集成 — 通过类目录入与 CSV 导入维护余额。"""

import logging
from typing import List

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.integrations.base import BaseIntegration
from app.models import AssetCategory, AssetSource, BalanceHistoryPoint, ManualAssetEntry, PortfolioTransaction
from app.services.asset_service import AssetService

logger = logging.getLogger(__name__)

DEUTSCHE_BANK_CATEGORY_NAME = "德意志银行"


class DeutscheBankManualIntegration(BaseIntegration):
    """德银手动/CSV 数据源 — 读取「德意志银行」类目下的账户余额。"""

    source = AssetSource.DEUTSCHE_BANK

    def __init__(self, db: AsyncSession):
        super().__init__(db)
        self.asset_service = AssetService(db)

    async def is_configured(self) -> bool:
        category = await self._get_category()
        if category and category.entries:
            return True

        tx_count = (
            await self.db.execute(
                select(func.count())
                .select_from(PortfolioTransaction)
                .where(PortfolioTransaction.source == AssetSource.DEUTSCHE_BANK)
            )
        ).scalar_one()
        if tx_count > 0:
            return True

        balance_count = (
            await self.db.execute(
                select(func.count())
                .select_from(BalanceHistoryPoint)
                .where(BalanceHistoryPoint.source == AssetSource.DEUTSCHE_BANK)
            )
        ).scalar_one()
        return balance_count > 0

    async def _get_category(self) -> AssetCategory | None:
        stmt = (
            select(AssetCategory)
            .options(selectinload(AssetCategory.entries))
            .where(AssetCategory.name == DEUTSCHE_BANK_CATEGORY_NAME)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def fetch_assets(self) -> List[dict]:
        category = await self._get_category()
        if not category or not category.entries:
            return []

        seen: set[str] = set()
        assets: List[dict] = []
        for entry in sorted(category.entries, key=lambda e: e.recorded_at, reverse=True):
            if entry.name in seen:
                continue
            seen.add(entry.name)
            assets.append({
                "asset_type": entry.asset_type,
                "name": entry.name,
                "value": entry.value,
                "currency": entry.currency,
                "metadata": {
                    "manual_entry_id": entry.id,
                    "note": entry.note,
                    "category_id": category.id,
                },
                "recorded_at": entry.recorded_at,
            })
        return assets

    async def sync(self) -> int:
        assets = await self.fetch_assets()
        if assets:
            await self.asset_service.replace_source_assets(AssetSource.DEUTSCHE_BANK, assets)
        return len(assets)
