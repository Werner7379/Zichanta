"""API 路由 — 资产管理与手动录入。"""



import csv

import io

from typing import List



from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from sqlalchemy.ext.asyncio import AsyncSession



from app.database import get_db

from app.models import AssetSource

from app.schemas import (

    CsvImportResult,

    ManualAssetCreate,

    ManualAssetOut,

    ManualAssetUpdate,

    NormalizedAssetOut,

)

from app.services.asset_service import AssetService

from app.services.sync_service import SyncService



router = APIRouter(prefix="/assets", tags=["资产"])





@router.get("", response_model=List[NormalizedAssetOut])

async def list_assets(

    source: AssetSource | None = None,

    db: AsyncSession = Depends(get_db),

):

    """获取归一化资产列表。"""

    svc = AssetService(db)

    return await svc.get_latest_assets(source=source)





@router.post("/manual", response_model=ManualAssetOut)

async def create_manual_asset(

    data: ManualAssetCreate,

    db: AsyncSession = Depends(get_db),

):

    """手动录入资产到指定自定义类目。"""

    svc = AssetService(db)

    entry = await svc.upsert_manual_entry(data)

    sync_svc = SyncService(db)

    await sync_svc.sync_source(AssetSource.CUSTOM)



    from app.services.category_service import CategoryService

    cat_svc = CategoryService(db)

    entries = await cat_svc.get_latest_entries(data.category_id)

    saved = next(e for e in entries if e.id == entry.id)

    return svc.entry_to_out(saved)





@router.put("/manual/{entry_id}", response_model=ManualAssetOut)

async def update_manual_asset(

    entry_id: int,

    data: ManualAssetUpdate,

    db: AsyncSession = Depends(get_db),

):

    """更新已有手动资产。"""

    svc = AssetService(db)

    entry = await svc.update_manual_entry(entry_id, data)

    if not entry:

        raise HTTPException(status_code=404, detail="资产记录不存在")



    sync_svc = SyncService(db)

    await sync_svc.sync_source(AssetSource.CUSTOM)

    return svc.entry_to_out(entry)





@router.post("/import-csv", response_model=CsvImportResult)

async def import_csv(

    file: UploadFile = File(...),

    db: AsyncSession = Depends(get_db),

):

    """CSV 批量导入手动资产。



    CSV 格式: category,name,value,currency,asset_type,note

    category 为自定义类目名称，不存在则自动创建。

    """

    content = await file.read()

    text = content.decode("utf-8-sig")

    reader = csv.DictReader(io.StringIO(text))

    rows = list(reader)



    svc = AssetService(db)

    imported, skipped, errors = await svc.import_manual_from_csv(rows)



    if imported > 0:

        sync_svc = SyncService(db)

        await sync_svc.sync_source(AssetSource.CUSTOM)



    return CsvImportResult(imported=imported, skipped=skipped, errors=errors)

