"""手动数据源集成 — 用户自定义类目资产。"""

import logging
from typing import List

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.integrations.base import BaseIntegration
from app.integrations.deutsche_bank_manual import DEUTSCHE_BANK_CATEGORY_NAME
from app.models import AssetCategory, AssetSource, ManualAssetEntry
from app.services.asset_service import AssetService

logger = logging.getLogger(__name__)


class CustomCategoriesIntegration(BaseIntegration):
    """自定义类目资产的聚合同步。"""

    source = AssetSource.CUSTOM

    def __init__(self, db: AsyncSession):
        super().__init__(db)
        self.asset_service = AssetService(db)

    async def is_configured(self) -> bool:
        stmt = select(ManualAssetEntry).limit(1)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none() is not None

    async def fetch_assets(self) -> List[dict]:
        """从所有自定义类目获取最新资产。"""
        stmt = (
            select(AssetCategory)
            .options(selectinload(AssetCategory.entries))
        )
        result = await self.db.execute(stmt)
        categories = result.scalars().all()

        assets: List[dict] = []
        for cat in categories:
            if cat.name == DEUTSCHE_BANK_CATEGORY_NAME:
                continue
            seen: set[str] = set()
            for entry in sorted(cat.entries, key=lambda e: e.recorded_at, reverse=True):
                if entry.name in seen:
                    continue
                seen.add(entry.name)
                assets.append({
                    "asset_type": entry.asset_type,
                    "name": entry.name,
                    "value": entry.value,
                    "currency": entry.currency,
                    "category_id": cat.id,
                    "category_name": cat.name,
                    "metadata": {
                        "manual_entry_id": entry.id,
                        "note": entry.note,
                        "category_id": cat.id,
                    },
                    "recorded_at": entry.recorded_at,
                })

        return assets

    async def sync(self) -> int:
        """同步所有自定义类目资产到归一化表。"""
        assets = await self.fetch_assets()
        if assets:
            await self.asset_service.replace_custom_assets(assets)
        return len(assets)
