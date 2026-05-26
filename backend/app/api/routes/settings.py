"""API 路由 — 集成配置（网页可更新）。"""

from typing import Any, Dict

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services.settings_service import SettingsService

router = APIRouter(prefix="/settings", tags=["设置"])


@router.get("/integrations")
async def get_integration_settings(db: AsyncSession = Depends(get_db)):
    """获取各集成配置（密钥已脱敏）。"""
    return await SettingsService(db).get_integrations_view()


@router.put("/integrations")
async def update_integration_settings(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
):
    """更新集成配置（写入数据库，覆盖 .env）。"""
    return await SettingsService(db).update_integrations(payload)
