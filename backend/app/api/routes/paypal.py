"""API 路由 — PayPal 集成状态与同步。"""

from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.integrations.paypal import PayPalIntegration
from app.models import AssetSource
from app.schemas import PortfolioTransactionOut, SyncResult
from app.services.portfolio_service import PortfolioService
from app.services.sync_service import SyncService

router = APIRouter(prefix="/integrations/paypal", tags=["PayPal"])


@router.get("/status")
async def paypal_status(db: AsyncSession = Depends(get_db)):
    """检查 PayPal 配置、余额 API 与交易同步状态。"""
    integration = PayPalIntegration(db)
    return await integration.check_status()


@router.get("/transactions", response_model=List[PortfolioTransactionOut])
async def list_paypal_transactions(db: AsyncSession = Depends(get_db)):
    """获取 PayPal API 同步的交易历史。"""
    svc = PortfolioService(db)
    return await svc.get_transactions(AssetSource.PAYPAL)


@router.post("/sync", response_model=SyncResult)
async def paypal_sync(db: AsyncSession = Depends(get_db)):
    """同步 PayPal 余额与交易历史。"""
    sync_svc = SyncService(db)
    return await sync_svc.sync_source(AssetSource.PAYPAL)
