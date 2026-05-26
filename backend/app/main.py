"""资产塔 — 个人净资产控制塔 FastAPI 应用入口。"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import assets, categories, dashboard, deutsche_bank, finapi, paypal, portfolio, settings as settings_routes, sync, trade_republic, transactions
from app.config import get_settings
from app.database import ensure_schema

try:
    from app.__version__ import BUILD_ID
except ImportError:
    BUILD_ID = "unknown"

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期 — 启动时初始化数据库表。"""
    from apscheduler.schedulers.asyncio import AsyncIOScheduler

    from app.config import Settings, get_settings
    from app.database import AsyncSessionLocal, engine
    from app.models import AssetSource
    from app.services.settings_service import EffectiveSettings
    from app.services.sync_service import SyncService
    from app.services.prewarm_service import PrewarmService

    get_settings.cache_clear()

    await ensure_schema()
    logger.info("数据库表已初始化")

    scheduler = AsyncIOScheduler()
    settings = Settings()
    scheduler_started = False

    async def scheduled_tr_sync():
        async with AsyncSessionLocal() as db:
            effective = await EffectiveSettings.load(db)
            if not effective.tr_auto_sync_enabled:
                return
            logger.info("定时同步 Trade Republic...")
            try:
                result = await SyncService(db).sync_source(AssetSource.TRADE_REPUBLIC)
                await db.commit()
                logger.info("Trade Republic 定时同步: %s", result.message)
            except Exception as exc:
                logger.warning("Trade Republic 定时同步失败: %s", exc)
                await db.rollback()

    async def scheduled_tr_prewarm():
        async with AsyncSessionLocal() as db:
            effective = await EffectiveSettings.load(db)
            if not effective.tr_configured:
                return
            try:
                await PrewarmService(db).warm_tr_domain()
                await db.commit()
            except Exception as exc:
                logger.warning("Trade Republic 预热失败: %s", exc)
                await db.rollback()

    async with AsyncSessionLocal() as db:
        effective = await EffectiveSettings.load(db)
    if effective.tr_auto_sync_enabled:
        scheduler.add_job(
            scheduled_tr_sync,
            "interval",
            hours=effective.tr_auto_sync_hours,
            id="tr_auto_sync",
            replace_existing=True,
        )
        scheduler.add_job(
            scheduled_tr_prewarm,
            "interval",
            minutes=15,
            id="tr_cache_prewarm",
            replace_existing=True,
        )
        scheduler.start()
        scheduler_started = True
        logger.info("Trade Republic 定时同步已启用，每 %s 小时", effective.tr_auto_sync_hours)

    yield

    if scheduler_started:
        scheduler.shutdown(wait=False)
    await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="资产塔 — 个人净资产控制塔",
        description="个人财富单一数据源：净资产汇总、资产分解、历史趋势",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(dashboard.router, prefix="/api/v1")
    app.include_router(categories.router, prefix="/api/v1")
    app.include_router(assets.router, prefix="/api/v1")
    app.include_router(portfolio.router, prefix="/api/v1")
    app.include_router(finapi.router, prefix="/api/v1")
    app.include_router(deutsche_bank.router, prefix="/api/v1")
    app.include_router(paypal.router, prefix="/api/v1")
    app.include_router(trade_republic.router, prefix="/api/v1")
    app.include_router(settings_routes.router, prefix="/api/v1")
    app.include_router(transactions.router, prefix="/api/v1")
    app.include_router(sync.router, prefix="/api/v1")

    @app.get("/health")
    async def health():
        from sqlalchemy import func, select

        from app.database import AsyncSessionLocal
        from app.models import AssetSource, NormalizedAsset, PortfolioTransaction

        settings = get_settings()
        async with AsyncSessionLocal() as db:
            tr_count = (
                await db.execute(
                    select(func.count())
                    .select_from(NormalizedAsset)
                    .where(NormalizedAsset.source == AssetSource.TRADE_REPUBLIC)
                )
            ).scalar_one()
            tr_optionsschein = (
                await db.execute(
                    select(func.count())
                    .select_from(NormalizedAsset)
                    .where(
                        NormalizedAsset.source == AssetSource.TRADE_REPUBLIC,
                        NormalizedAsset.name.contains("Optionsschein"),
                    )
                )
            ).scalar_one()
            tx_count = (
                await db.execute(select(func.count()).select_from(PortfolioTransaction))
            ).scalar_one()

        return {
            "status": "ok",
            "service": "资产塔",
            "build_id": BUILD_ID,
            "paypal_mode": settings.paypal_mode,
            "paypal_sync_sandbox": settings.paypal_sync_sandbox,
            "tr_configured": settings.tr_configured,
            "tr_assets_in_db": tr_count,
            "tr_optionsschein_count": tr_optionsschein,
            "portfolio_transactions": tx_count,
        }

    return app


app = create_app()
