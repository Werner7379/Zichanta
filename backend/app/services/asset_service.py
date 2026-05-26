"""资产归一化服务 — 将各来源资产统一为标准格式。"""

import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import AssetSource, AssetType, ManualAssetEntry, NormalizedAsset
from app.schemas import ManualAssetCreate, ManualAssetOut, ManualAssetUpdate, NormalizedAssetOut
from app.services.fx_service import FxService

logger = logging.getLogger(__name__)

# 自动同步来源中文标签
SOURCE_LABELS: dict[AssetSource, str] = {
    AssetSource.DEUTSCHE_BANK: "德意志银行",
    AssetSource.PAYPAL: "PayPal",
    AssetSource.TRADE_REPUBLIC: "Trade Republic",
    AssetSource.CUSTOM: "自定义类目",
}


class AssetService:
    """资产归一化与管理服务。"""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.fx = FxService(db)

    async def normalize_and_store(
        self,
        source: AssetSource,
        asset_type: AssetType,
        name: str,
        value: Decimal,
        currency: str,
        symbol: Optional[str] = None,
        metadata: Optional[dict] = None,
        recorded_at: Optional[datetime] = None,
        category_id: Optional[int] = None,
        category_name: Optional[str] = None,
    ) -> NormalizedAsset:
        """将单条资产归一化并写入数据库。"""
        rates = await self.fx.get_rates()
        value_eur = self.fx.to_eur(value, currency, rates)
        value_cny = self.fx.from_eur(value_eur, "CNY", rates)

        fx_rate = Decimal("1")
        if currency.upper() != "EUR":
            ecb_rate = rates.get(currency.upper())
            if ecb_rate:
                fx_rate = Decimal("1") / ecb_rate

        asset = NormalizedAsset(
            source=source,
            category_id=category_id,
            category_name=category_name,
            asset_type=asset_type,
            name=name,
            symbol=symbol,
            value=value,
            currency=currency.upper(),
            value_eur=value_eur,
            value_cny=value_cny,
            fx_rate_to_eur=fx_rate,
            metadata_json=metadata,
            recorded_at=recorded_at or datetime.now(timezone.utc),
        )
        self.db.add(asset)
        await self.db.flush()
        return asset

    async def replace_source_assets(
        self,
        source: AssetSource,
        assets: List[dict],
    ) -> List[NormalizedAsset]:
        """替换某来源的全部资产快照（先删后插）。"""
        await self.db.execute(
            delete(NormalizedAsset).where(NormalizedAsset.source == source)
        )
        results = []
        for a in assets:
            asset = await self.normalize_and_store(
                source=source,
                asset_type=a.get("asset_type", AssetType.CASH),
                name=a["name"],
                value=Decimal(str(a["value"])),
                currency=a["currency"],
                symbol=a.get("symbol"),
                metadata=a.get("metadata"),
                recorded_at=a.get("recorded_at"),
                category_id=a.get("category_id"),
                category_name=a.get("category_name"),
            )
            results.append(asset)
        return results

    async def replace_custom_assets(self, assets: List[dict]) -> List[NormalizedAsset]:
        """替换所有自定义类目资产（不影响自动同步来源）。"""
        await self.db.execute(
            delete(NormalizedAsset).where(NormalizedAsset.source == AssetSource.CUSTOM)
        )
        results = []
        for a in assets:
            asset = await self.normalize_and_store(
                source=AssetSource.CUSTOM,
                asset_type=a.get("asset_type", AssetType.CASH),
                name=a["name"],
                value=Decimal(str(a["value"])),
                currency=a["currency"],
                metadata=a.get("metadata"),
                recorded_at=a.get("recorded_at"),
                category_id=a.get("category_id"),
                category_name=a.get("category_name"),
            )
            results.append(asset)
        return results

    async def get_latest_assets(self, source: Optional[AssetSource] = None) -> List[NormalizedAssetOut]:
        """获取最新资产列表。"""
        stmt = select(NormalizedAsset).order_by(NormalizedAsset.recorded_at.desc())
        if source:
            stmt = stmt.where(NormalizedAsset.source == source)
        result = await self.db.execute(stmt)
        return [NormalizedAssetOut.model_validate(a) for a in result.scalars().all()]

    async def upsert_manual_entry(self, data: ManualAssetCreate) -> ManualAssetEntry:
        """创建或更新手动资产（同类目+同名则更新数值）。"""
        from app.models import AssetCategory

        stmt = select(AssetCategory).where(AssetCategory.id == data.category_id)
        result = await self.db.execute(stmt)
        category = result.scalar_one_or_none()
        if not category:
            raise ValueError(f"类目 ID {data.category_id} 不存在")

        stmt = select(ManualAssetEntry).where(
            ManualAssetEntry.category_id == data.category_id,
            ManualAssetEntry.name == data.name,
        )
        result = await self.db.execute(stmt)
        existing = result.scalar_one_or_none()

        now = datetime.now(timezone.utc)
        if existing:
            existing.value = data.value
            existing.currency = data.currency
            existing.asset_type = data.asset_type
            existing.note = data.note
            existing.recorded_at = now
            entry = existing
        else:
            entry = ManualAssetEntry(
                category_id=data.category_id,
                asset_type=data.asset_type,
                name=data.name,
                value=data.value,
                currency=data.currency,
                note=data.note,
                recorded_at=now,
            )
            self.db.add(entry)

        category.updated_at = now
        await self.db.flush()
        return entry

    async def update_manual_entry(self, entry_id: int, data: ManualAssetUpdate) -> Optional[ManualAssetEntry]:
        """更新已有手动资产记录。"""
        from app.models import AssetCategory

        stmt = (
            select(ManualAssetEntry)
            .options(selectinload(ManualAssetEntry.category))
            .where(ManualAssetEntry.id == entry_id)
        )
        result = await self.db.execute(stmt)
        entry = result.scalar_one_or_none()
        if not entry:
            return None

        now = datetime.now(timezone.utc)
        if data.name is not None:
            entry.name = data.name
        if data.value is not None:
            entry.value = data.value
        if data.currency is not None:
            entry.currency = data.currency
        if data.asset_type is not None:
            entry.asset_type = data.asset_type
        if data.note is not None:
            entry.note = data.note
        entry.recorded_at = now
        if entry.category:
            entry.category.updated_at = now
        await self.db.flush()
        return entry

    async def import_manual_from_csv(self, rows: List[dict]) -> tuple[int, int, List[str]]:
        """从 CSV 行批量导入手动资产。

        CSV 格式: category,name,value,currency,asset_type,note
        category 为类目名称，不存在则自动创建。
        """
        from app.models import AssetCategory
        from app.services.category_service import CategoryService

        imported = 0
        skipped = 0
        errors: List[str] = []
        type_map = {t.value: t for t in AssetType}
        cat_svc = CategoryService(self.db)

        for i, row in enumerate(rows, start=1):
            try:
                category_name = row.get("category", "").strip()
                if not category_name:
                    errors.append(f"第 {i} 行: 缺少类目名称")
                    skipped += 1
                    continue

                stmt = select(AssetCategory).where(AssetCategory.name == category_name)
                result = await self.db.execute(stmt)
                category = result.scalar_one_or_none()
                if not category:
                    from app.schemas import CategoryCreate
                    category = await cat_svc.create_category(
                        CategoryCreate(name=category_name)
                    )

                asset_type_str = row.get("asset_type", "cash").strip().lower()
                asset_type = type_map.get(asset_type_str, AssetType.CASH)

                await self.upsert_manual_entry(
                    ManualAssetCreate(
                        category_id=category.id,
                        asset_type=asset_type,
                        name=row["name"].strip(),
                        value=Decimal(str(row["value"])),
                        currency=row.get("currency", "CNY").strip().upper(),
                        note=row.get("note"),
                    )
                )
                imported += 1
            except Exception as e:
                errors.append(f"第 {i} 行: {e}")
                skipped += 1

        return imported, skipped, errors

    @staticmethod
    def get_source_label(source: AssetSource) -> str:
        return SOURCE_LABELS.get(source, source.value)

    @staticmethod
    def entry_to_out(entry: ManualAssetEntry) -> ManualAssetOut:
        return ManualAssetOut(
            id=entry.id,
            category_id=entry.category_id,
            category_name=entry.category.name if entry.category else "",
            asset_type=entry.asset_type,
            name=entry.name,
            value=entry.value,
            currency=entry.currency,
            note=entry.note,
            recorded_at=entry.recorded_at,
        )
