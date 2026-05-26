"""API 路由 — Trade Republic 自动同步（pytr）。"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.integrations.trade_republic import TradeRepublicIntegration
from app.models import AssetSource
from app.schemas import SyncResult
from app.services.settings_service import EffectiveSettings
from app.services.sync_service import SyncService
from app.services.tr_pytr_service import (
    TradeRepublicAuthError,
    TradeRepublicPytrService,
    TradeRepublicRateLimitError,
)

router = APIRouter(prefix="/integrations/trade-republic", tags=["Trade Republic"])


class TrLoginCompleteRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)


async def _tr_service(db: AsyncSession) -> TradeRepublicPytrService:
    effective = await EffectiveSettings.load(db)
    return TradeRepublicPytrService(effective)


@router.get("/status")
async def trade_republic_status(db: AsyncSession = Depends(get_db)):
    """检查 Trade Republic 配置与登录状态。"""
    svc = await _tr_service(db)
    return await svc.get_status()


@router.post("/login/init")
async def trade_republic_login_init(db: AsyncSession = Depends(get_db)):
    """发起 Trade Republic 登录（会向 App 推送验证码）。"""
    svc = await _tr_service(db)
    if not svc.configured:
        raise HTTPException(status_code=400, detail="请先配置 TR 手机号和 PIN")
    try:
        return await svc.initiate_login()
    except TradeRepublicRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/login/complete")
async def trade_republic_login_complete(body: TrLoginCompleteRequest, db: AsyncSession = Depends(get_db)):
    """提交 App / SMS 验证码完成登录。"""
    svc = await _tr_service(db)
    try:
        await svc.complete_login(body.code)
        return {"connected": True, "message": "登录成功，会话已保存"}
    except TradeRepublicRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/login/resend")
async def trade_republic_login_resend(db: AsyncSession = Depends(get_db)):
    """重新发送 SMS 验证码。"""
    svc = await _tr_service(db)
    try:
        result = await svc.resend_login()
        return result
    except TradeRepublicRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except TradeRepublicAuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sync", response_model=SyncResult)
async def trade_republic_sync(
    include_transactions: bool = Query(
        False,
        description="是否同时用 pytr timeline 覆盖交易历史（不完整，建议用官方 CSV）",
    ),
    db: AsyncSession = Depends(get_db),
):
    """从 Trade Republic 拉取最新持仓与现金；交易历史默认请用官方 CSV 导入。"""
    sync_svc = SyncService(db)
    integration = TradeRepublicIntegration(db)
    if not await integration.is_configured():
        raise HTTPException(status_code=400, detail="请先配置 TR 手机号和 PIN")

    count = await integration.sync(include_transactions=include_transactions)
    await sync_svc.net_worth.update_sync_status(AssetSource.TRADE_REPUBLIC, success=True)
    await sync_svc.net_worth.create_snapshot()

    if include_transactions:
        tx_count = integration.last_transactions_imported
        message = f"同步成功（pytr 导入 {tx_count} 条交易）" if tx_count else "同步成功（持仓已更新）"
    else:
        message = "同步成功（仅持仓；交易历史请导入官方 CSV）"

    return SyncResult(
        source=AssetSource.TRADE_REPUBLIC,
        success=True,
        message=message,
        assets_synced=count,
    )
