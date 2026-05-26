"""自定义类目服务 — 用户自行创建与管理资产类目。"""

import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import AssetCategory, ManualAssetEntry, NormalizedAsset
from app.schemas import CategoryCreate, CategoryOut, CategoryUpdate
from app.services.fx_service import FxService

logger = logging.getLogger(__name__)


class CategoryService:
    """自定义资产类目 CRUD 服务。"""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.fx = FxService(db)

    async def list_categories(self) -> List[CategoryOut]:
        """获取所有类目及其资产汇总。"""
        stmt = (
            select(AssetCategory)
            .options(selectinload(AssetCategory.entries))
            .order_by(AssetCategory.updated_at.desc())
        )
        result = await self.db.execute(stmt)
        categories = result.scalars().all()
        rates = await self.fx.get_rates()

        output: List[CategoryOut] = []
        for cat in categories:
            latest: dict[str, ManualAssetEntry] = {}
            for entry in sorted(cat.entries, key=lambda e: e.recorded_at, reverse=True):
                if entry.name not in latest:
                    latest[entry.name] = entry

            total_eur = Decimal("0")
            total_cny = Decimal("0")
            for entry in latest.values():
                eur = self.fx.to_eur(entry.value, entry.currency, rates)
                cny = self.fx.from_eur(eur, "CNY", rates)
                total_eur += eur
                total_cny += cny

            output.append(
                CategoryOut(
                    id=cat.id,
                    name=cat.name,
                    description=cat.description,
                    asset_count=len(latest),
                    total_eur=total_eur if latest else None,
                    total_cny=total_cny if latest else None,
                    created_at=cat.created_at,
                    updated_at=cat.updated_at,
                )
            )
        return output

    async def get_category(self, category_id: int) -> Optional[AssetCategory]:
        stmt = select(AssetCategory).where(AssetCategory.id == category_id)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def create_category(self, data: CategoryCreate) -> AssetCategory:
        """创建新类目。"""
        category = AssetCategory(name=data.name, description=data.description)
        self.db.add(category)
        await self.db.flush()
        return category

    async def update_category(self, category_id: int, data: CategoryUpdate) -> Optional[AssetCategory]:
        """更新类目信息。"""
        category = await self.get_category(category_id)
        if not category:
            return None

        if data.name is not None:
            category.name = data.name
        if data.description is not None:
            category.description = data.description
        category.updated_at = datetime.now(timezone.utc)
        await self.db.flush()
        return category

    async def delete_category(self, category_id: int) -> bool:
        """删除类目及其下所有手动资产。"""
        category = await self.get_category(category_id)
        if not category:
            return False

        await self.db.execute(
            delete(NormalizedAsset).where(NormalizedAsset.category_id == category_id)
        )
        await self.db.execute(
            delete(ManualAssetEntry).where(ManualAssetEntry.category_id == category_id)
        )
        await self.db.delete(category)
        await self.db.flush()
        return True

    async def get_latest_entries(self, category_id: int) -> List[ManualAssetEntry]:
        """获取类目下各资产的最新记录。"""
        stmt = (
            select(ManualAssetEntry)
            .options(selectinload(ManualAssetEntry.category))
            .where(ManualAssetEntry.category_id == category_id)
            .order_by(ManualAssetEntry.recorded_at.desc())
        )
        result = await self.db.execute(stmt)
        entries = result.scalars().all()

        seen: set[str] = set()
        latest: List[ManualAssetEntry] = []
        for entry in entries:
            if entry.name not in seen:
                seen.add(entry.name)
                latest.append(entry)
        return latest
