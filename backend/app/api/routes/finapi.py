"""API 路由 — FinAPI 银行连接（德意志银行等）。"""

import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models import AssetSource
from app.services.finapi_service import FinAPIService
from app.services.sync_service import SyncService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/integrations/finapi", tags=["FinAPI"])


def _mode_label() -> str:
    return "sandbox" if get_settings().finapi_sandbox else "live"


@router.get("/status")
async def finapi_status(db: AsyncSession = Depends(get_db)):
    """检查 FinAPI 配置与银行连接状态。"""
    svc = FinAPIService(db)
    if not svc.configured:
        return {
            "configured": False,
            "connected": False,
            "mode": _mode_label(),
            "message": "请配置 FINAPI_CLIENT_ID 和 FINAPI_CLIENT_SECRET",
        }

    try:
        accounts = await svc.fetch_accounts()
        return {
            "configured": True,
            "connected": len(accounts) > 0,
            "mode": _mode_label(),
            "account_count": len(accounts),
            "accounts": [
                {
                    "name": a.get("accountName"),
                    "iban": a.get("iban"),
                    "balance": a.get("balance"),
                    "currency": a.get("accountCurrency"),
                    "bank": a.get("bankName"),
                }
                for a in accounts
            ],
        }
    except Exception as e:
        return {
            "configured": True,
            "connected": False,
            "mode": _mode_label(),
            "message": str(e),
        }


@router.post("/connect")
async def finapi_connect(db: AsyncSession = Depends(get_db)):
    """创建 finAPI Web Form，返回 URL 供用户在浏览器中登录德银并授权。"""
    svc = FinAPIService(db)
    if not svc.configured:
        raise HTTPException(status_code=400, detail="FinAPI 未配置")

    try:
        await svc.ensure_user()
        form = await svc.create_bank_connection_web_form()
        settings = get_settings()
        sandbox_hint = (
            "沙盒：选择 finAPI Test Bank，用户名/密码均为 demo。"
            if settings.finapi_sandbox
            else "正式：选择 Deutsche Bank，完成网银 SCA 验证。"
        )
        return {
            "web_form_id": form.get("id"),
            "web_form_url": form.get("url"),
            "expires_at": form.get("expiresAt"),
            "instructions": f"请在浏览器打开 web_form_url 完成授权。{sandbox_hint} 完成后点击「立即同步」。",
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/callback")
async def finapi_callback(db: AsyncSession = Depends(get_db)):
    """finAPI Web Form 完成后的服务端回调（可选），自动同步并跳回前端。"""
    settings = get_settings()
    redirect = settings.finapi_redirect_url.split("?")[0]
    if "finapi=connected" not in settings.finapi_redirect_url:
        redirect = f"{redirect}?finapi=connected"

    try:
        sync_svc = SyncService(db)
        result = await sync_svc.sync_source(AssetSource.DEUTSCHE_BANK)
        await db.commit()
        logger.info("FinAPI 回调同步: %s", result.message)
    except Exception as exc:
        logger.warning("FinAPI 回调同步失败: %s", exc)
        await db.rollback()

    return RedirectResponse(url=redirect, status_code=302)


@router.post("/sync")
async def finapi_sync(db: AsyncSession = Depends(get_db)):
    """同步 finAPI 已连接银行账户到资产塔。"""
    sync_svc = SyncService(db)
    return await sync_svc.sync_source(AssetSource.DEUTSCHE_BANK)
