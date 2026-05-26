"""API 路由 — 仪表盘与净资产。"""

from datetime import date, datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas import (
    DashboardResponse,
    NetWorthHistoryPoint,
    NetWorthSummary,
    SourceSyncStatusOut,
)
from app.services.fx_service import FxService
from app.services.net_worth_service import NetWorthService

router = APIRouter(prefix="/dashboard", tags=["仪表盘"])


def _to_datetime(value: Optional[date], *, end_of_day: bool = False) -> Optional[datetime]:
    if value is None:
        return None
    dt = datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    if end_of_day:
        return dt.replace(hour=23, minute=59, second=59)
    return dt


@router.get("", response_model=DashboardResponse)
async def get_dashboard(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """获取完整仪表盘数据（可选日期范围过滤历史）。"""
    net_worth_svc = NetWorthService(db)
    fx_svc = FxService(db)

    net_worth = await net_worth_svc.compute_current()
    history = await net_worth_svc.get_history(
        limit=0,
        start_date=_to_datetime(start_date),
        end_date=_to_datetime(end_date, end_of_day=True),
    )
    sync_status = await net_worth_svc.get_sync_status()
    rates = await fx_svc.get_rates()

    return DashboardResponse(
        net_worth=net_worth,
        history=history,
        sync_status=sync_status,
        fx_rates=rates,
    )

@router.get("/net-worth", response_model=NetWorthSummary)
async def get_net_worth(db: AsyncSession = Depends(get_db)):
    """获取当前净资产汇总。"""
    svc = NetWorthService(db)
    return await svc.compute_current()


@router.get("/history", response_model=List[NetWorthHistoryPoint])
async def get_history(
    limit: int = Query(0, ge=0, description="0 表示返回全部历史"),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """获取净资产历史趋势。"""
    svc = NetWorthService(db)
    return await svc.get_history(
        limit=limit if limit > 0 else 0,
        start_date=_to_datetime(start_date),
        end_date=_to_datetime(end_date, end_of_day=True),
    )

@router.get("/sync-status", response_model=List[SourceSyncStatusOut])
async def get_sync_status(db: AsyncSession = Depends(get_db)):
    """获取各数据源同步状态。"""
    svc = NetWorthService(db)
    return await svc.get_sync_status()
