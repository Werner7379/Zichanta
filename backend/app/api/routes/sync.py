"""API 路由 — 数据同步与集成。"""

from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.integrations.psd2_deutsche_bank import DeutscheBankPSD2Integration
from app.models import AssetSource
from app.schemas import FxRateOut, SyncResult
from app.services.fx_service import FxService
from app.services.sync_service import SyncService

router = APIRouter(prefix="/sync", tags=["同步"])


@router.post("/all", response_model=List[SyncResult])
async def sync_all(db: AsyncSession = Depends(get_db)):
    """同步所有数据源并创建净资产快照。"""
    svc = SyncService(db)
    return await svc.sync_all()


@router.post("/{source}", response_model=SyncResult)
async def sync_source(source: AssetSource, db: AsyncSession = Depends(get_db)):
    """同步单个数据源。"""
    svc = SyncService(db)
    return await svc.sync_source(source)


@router.get("/fx-rates", response_model=List[FxRateOut])
async def get_fx_rates(
    refresh: bool = False,
    db: AsyncSession = Depends(get_db),
):
    """获取当前汇率。"""
    svc = FxService(db)
    rates = await svc.get_rates(force_refresh=refresh)
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    return [
        FxRateOut(target_currency=currency, rate=rate, fetched_at=now)
        for currency, rate in rates.items()
        if currency != "EUR"
    ]


@router.post("/fx-rates/refresh")
async def refresh_fx_rates(db: AsyncSession = Depends(get_db)):
    """强制从 ECB 刷新汇率。"""
    svc = FxService(db)
    rates = await svc.refresh_rates()
    return {"refreshed_currencies": list(rates.keys())}


@router.get("/psd2/deutsche-bank/authorize")
async def psd2_authorize(db: AsyncSession = Depends(get_db)):
    """获取 Deutsche Bank PSD2 OAuth 授权 URL。"""
    integration = DeutscheBankPSD2Integration(db)
    if not await integration.is_configured():
        raise HTTPException(status_code=400, detail="Deutsche Bank PSD2 未配置")
    return {"authorization_url": integration.get_authorization_url()}
