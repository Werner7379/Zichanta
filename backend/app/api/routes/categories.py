"""API 路由 — 自定义类目管理。"""

from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import AssetSource
from app.schemas import (
    CategoryCreate,
    CategoryOut,
    CategoryUpdate,
    ManualAssetCreate,
    ManualAssetOut,
    ManualAssetUpdate,
)
from app.services.asset_service import AssetService
from app.services.category_service import CategoryService
from app.services.sync_service import SyncService

router = APIRouter(prefix="/categories", tags=["自定义类目"])


async def _sync_custom(db: AsyncSession) -> None:
    """同步自定义类目资产到归一化表。"""
    sync_svc = SyncService(db)
    await sync_svc.sync_source(AssetSource.CUSTOM)


@router.get("", response_model=List[CategoryOut])
async def list_categories(db: AsyncSession = Depends(get_db)):
    """获取所有自定义类目。"""
    svc = CategoryService(db)
    return await svc.list_categories()


@router.post("", response_model=CategoryOut)
async def create_category(data: CategoryCreate, db: AsyncSession = Depends(get_db)):
    """创建新的自定义类目。"""
    svc = CategoryService(db)
    cat = await svc.create_category(data)
    categories = await svc.list_categories()
    return next(c for c in categories if c.id == cat.id)


@router.put("/{category_id}", response_model=CategoryOut)
async def update_category(
    category_id: int,
    data: CategoryUpdate,
    db: AsyncSession = Depends(get_db),
):
    """更新类目名称或描述。"""
    svc = CategoryService(db)
    cat = await svc.update_category(category_id, data)
    if not cat:
        raise HTTPException(status_code=404, detail="类目不存在")
    categories = await svc.list_categories()
    return next(c for c in categories if c.id == cat.id)


@router.delete("/{category_id}")
async def delete_category(category_id: int, db: AsyncSession = Depends(get_db)):
    """删除类目及其下所有资产。"""
    svc = CategoryService(db)
    deleted = await svc.delete_category(category_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="类目不存在")
    return {"deleted": True}


@router.get("/{category_id}/assets", response_model=List[ManualAssetOut])
async def list_category_assets(category_id: int, db: AsyncSession = Depends(get_db)):
    """获取类目下的最新资产列表。"""
    cat_svc = CategoryService(db)
    if not await cat_svc.get_category(category_id):
        raise HTTPException(status_code=404, detail="类目不存在")

    entries = await cat_svc.get_latest_entries(category_id)
    asset_svc = AssetService(db)
    return [asset_svc.entry_to_out(e) for e in entries]


@router.post("/{category_id}/assets", response_model=ManualAssetOut)
async def upsert_category_asset(
    category_id: int,
    data: ManualAssetCreate,
    db: AsyncSession = Depends(get_db),
):
    """在类目下录入或更新资产（同名则更新数值）。"""
    payload = data.model_copy(update={"category_id": category_id})

    cat_svc = CategoryService(db)
    if not await cat_svc.get_category(category_id):
        raise HTTPException(status_code=404, detail="类目不存在")

    asset_svc = AssetService(db)
    entry = await asset_svc.upsert_manual_entry(payload)
    await _sync_custom(db)

    entries = await cat_svc.get_latest_entries(category_id)
    saved = next(e for e in entries if e.id == entry.id)
    return asset_svc.entry_to_out(saved)
