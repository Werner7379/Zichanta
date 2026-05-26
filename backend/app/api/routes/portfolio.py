"""API 路由 — 投资组合管理。"""

import csv
import io
import logging

from datetime import date, datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import AssetSource
from app.schemas import (
    CsvImportResult,
    PortfolioOverrideCreate,
    PortfolioOverrideOut,
    PortfolioPositionOut,
    PortfolioSummary,
    PortfolioTransactionCreate,
    PortfolioTransactionOut,
    SyncResult,
    TrCompanyDetail,
    TrCompanySummary,
    TrCompanyTransactionRow,
    TrTimingReview,
    TrTimingReviewEntry,
    TrDashboardResponse,
    MarketSearchResult,
    TrInstrumentChartResponse,
    TrPortfolioOverview,
    TrWatchlistItem,
    TrWatchlistUpdate,
)
from app.services.market_data_service import MarketDataService
from app.services.market_facade import MarketFacade
from app.services.materialized_analytics_service import MaterializedAnalyticsService
from app.services.perf import timed_ms
from app.services.portfolio_analytics_service import PortfolioAnalyticsService
from app.services.portfolio_service import PortfolioService
from app.services.sync_service import SyncService
from app.services.tr_dashboard_service import TrDashboardService

router = APIRouter(prefix="/portfolio", tags=["投资组合"])
logger = logging.getLogger(__name__)


def _to_datetime(value: Optional[date], *, end_of_day: bool = False) -> Optional[datetime]:
    if value is None:
        return None
    dt = datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    if end_of_day:
        return dt.replace(hour=23, minute=59, second=59)
    return dt


@router.get("/date-bounds")
async def get_tr_date_bounds(db: AsyncSession = Depends(get_db)):
    """TR 交易历史的最早/最晚日期（用于时间段滑块）。"""
    svc = PortfolioAnalyticsService(db)
    return await svc.get_transaction_date_bounds()


@router.get("/companies", response_model=List[TrCompanySummary])
async def list_tr_companies(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """获取 TR 交易过的全部公司/标的及总盈亏。"""
    mcache = MaterializedAnalyticsService(db)
    cache_key = f"companies:{start_date or ''}:{end_date or ''}"
    with timed_ms() as t:
        cached = await mcache.get(cache_key)
        if isinstance(cached, list):
            logger.info("companies cache_hit=1 elapsed_ms=%s", t["elapsed_ms"])
            return [TrCompanySummary(**row) for row in cached]

        svc = PortfolioAnalyticsService(db)
        rows = await svc.get_companies_summary(
            start_date=_to_datetime(start_date),
            end_date=_to_datetime(end_date, end_of_day=True),
        )
        await mcache.set(cache_key, rows)
    logger.info("companies cache_hit=0 elapsed_ms=%s", t["elapsed_ms"])
    return [TrCompanySummary(**row) for row in rows]


@router.get("/timing-review", response_model=TrTimingReview)
async def get_tr_timing_review(
    limit: int = Query(5, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
):
    """卖飞榜 / 逃顶榜：对比最近一笔亏卖/盈卖与现价（仅正股）。"""
    mcache = MaterializedAnalyticsService(db)
    cache_key = f"timing:{limit}"
    with timed_ms() as t:
        cached = await mcache.get(cache_key)
        if isinstance(cached, dict):
            logger.info("timing-review cache_hit=1 elapsed_ms=%s", t["elapsed_ms"])
            return TrTimingReview(**cached)

        svc = PortfolioAnalyticsService(db)
        data = await svc.get_timing_review(limit=limit)
        await mcache.set(cache_key, data)
    logger.info("timing-review cache_hit=0 elapsed_ms=%s", t["elapsed_ms"])
    return TrTimingReview(**data)


@router.get("/overview", response_model=TrPortfolioOverview)
async def get_tr_portfolio_overview(
    live: bool = Query(True, description="先从 TR API 同步最新持仓再分析"),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """TR 组合级投资分析（含清仓税后测算）。"""
    mcache = MaterializedAnalyticsService(db)
    cache_key = f"overview:{start_date or ''}:{end_date or ''}"
    with timed_ms() as t:
        if not live:
            cached = await mcache.get(cache_key)
            if isinstance(cached, dict):
                logger.info("overview cache_hit=1 live=0 elapsed_ms=%s", t["elapsed_ms"])
                return TrPortfolioOverview(**cached)

        if live:
            try:
                from app.integrations.trade_republic import TradeRepublicIntegration

                await TradeRepublicIntegration(db).sync_holdings()
            except Exception:
                pass
        svc = PortfolioAnalyticsService(db)
        data = await svc.get_portfolio_overview(
            start_date=_to_datetime(start_date),
            end_date=_to_datetime(end_date, end_of_day=True),
        )
        await mcache.set(cache_key, data)
    logger.info("overview cache_hit=0 live=%s elapsed_ms=%s", int(live), t["elapsed_ms"])
    return TrPortfolioOverview(**data)


@router.get("/companies/{symbol}", response_model=TrCompanyDetail)
async def get_tr_company_detail(
    symbol: str,
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """获取单个公司的交易历史与盈亏明细。"""
    mcache = MaterializedAnalyticsService(db)
    cache_key = f"company:{symbol.upper()}:{start_date or ''}:{end_date or ''}"
    with timed_ms() as t:
        cached = await mcache.get(cache_key)
        if isinstance(cached, dict):
            logger.info("company-detail cache_hit=1 symbol=%s elapsed_ms=%s", symbol, t["elapsed_ms"])
            return TrCompanyDetail(**cached)

        svc = PortfolioAnalyticsService(db)
        detail = await svc.get_company_detail(
            symbol,
            start_date=_to_datetime(start_date),
            end_date=_to_datetime(end_date, end_of_day=True),
        )
        if not detail:
            from fastapi import HTTPException

            raise HTTPException(status_code=404, detail="未找到该标的交易记录")
        out = TrCompanyDetail(
            summary=TrCompanySummary(**detail["summary"]),
            transactions=[TrCompanyTransactionRow(**row) for row in detail["transactions"]],
            ask_price=detail.get("ask_price"),
            bid_price=detail.get("bid_price"),
            quote_exchange=detail.get("quote_exchange"),
            pe_ratio=detail.get("pe_ratio"),
            forward_pe=detail.get("forward_pe"),
            pe_error=detail.get("pe_error"),
            tr_api_transactions=bool(detail.get("tr_api_transactions")),
        )
        await mcache.set(cache_key, out.model_dump(mode="json"))
    logger.info("company-detail cache_hit=0 symbol=%s elapsed_ms=%s", symbol, t["elapsed_ms"])
    return out


@router.get("/summary", response_model=PortfolioSummary)
async def get_portfolio_summary(
    source: AssetSource = AssetSource.TRADE_REPUBLIC,
    db: AsyncSession = Depends(get_db),
):
    """获取投资组合汇总。"""
    svc = PortfolioService(db)
    return await svc.get_portfolio_summary(source)


@router.get("/positions", response_model=List[PortfolioPositionOut])
async def list_positions(
    source: AssetSource = AssetSource.TRADE_REPUBLIC,
    db: AsyncSession = Depends(get_db),
):
    """获取持仓列表。"""
    svc = PortfolioService(db)
    return await svc.get_positions(source)


@router.get("/transactions", response_model=List[PortfolioTransactionOut])
async def list_transactions(
    source: AssetSource = AssetSource.TRADE_REPUBLIC,
    db: AsyncSession = Depends(get_db),
):
    """获取交易历史。"""
    svc = PortfolioService(db)
    return await svc.get_transactions(source)


@router.post("/transactions", response_model=PortfolioTransactionOut)
async def add_transaction(
    data: PortfolioTransactionCreate,
    db: AsyncSession = Depends(get_db),
):
    """添加交易记录（买入/卖出）。"""
    svc = PortfolioService(db)
    tx = await svc.add_transaction(data)
    sync_svc = SyncService(db)
    await sync_svc.sync_source(AssetSource.TRADE_REPUBLIC)
    await MaterializedAnalyticsService(db).bump_version()
    return PortfolioTransactionOut.model_validate(tx)


@router.post("/override", response_model=PortfolioOverrideOut)
async def set_portfolio_override(
    data: PortfolioOverrideCreate,
    db: AsyncSession = Depends(get_db),
):
    """设置投资组合手动覆盖总值（当无法自动估值时使用）。"""
    svc = PortfolioService(db)
    override = await svc.set_override(data)
    sync_svc = SyncService(db)
    await sync_svc.sync_source(data.source)
    return PortfolioOverrideOut.model_validate(override)


@router.post("/rebuild")
async def rebuild_portfolio(
    source: AssetSource = AssetSource.TRADE_REPUBLIC,
    db: AsyncSession = Depends(get_db),
):
    """Trade Republic 从 API 重新同步；其他来源从交易历史重建持仓。"""
    sync_svc = SyncService(db)
    if source == AssetSource.TRADE_REPUBLIC:
        result = await sync_svc.sync_source(source)
        await MaterializedAnalyticsService(db).bump_version()
        return {
            "rebuilt_positions": result.assets_synced or 0,
            "message": result.message,
            "api_only": True,
        }
    svc = PortfolioService(db)
    positions = await svc.rebuild_positions(source)
    await sync_svc.sync_source(source)
    await MaterializedAnalyticsService(db).bump_version()
    return {"rebuilt_positions": len(positions)}


@router.post("/import-csv", response_model=CsvImportResult)
async def import_portfolio_csv(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """导入 TR App 官方 Transaction export.csv（全量覆盖交易历史）。"""
    from fastapi import HTTPException

    from app.services.net_worth_service import NetWorthService

    raw = await file.read()
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            text = None
    if text is None:
        raise HTTPException(status_code=400, detail="无法解析 CSV 文件编码")

    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        raise HTTPException(status_code=400, detail="CSV 文件为空")

    svc = PortfolioService(db)
    try:
        imported, skipped, updated, errors = await svc.replace_tr_transactions_from_official_csv(rows)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await NetWorthService(db).create_snapshot()
    await MaterializedAnalyticsService(db).bump_version()
    return CsvImportResult(imported=imported, skipped=skipped, updated=updated, errors=errors)


@router.post("/sync", response_model=SyncResult)
async def sync_portfolio(
    source: AssetSource = AssetSource.TRADE_REPUBLIC,
    db: AsyncSession = Depends(get_db),
):
    """同步 Trade Republic 投资组合到净资产。"""
    sync_svc = SyncService(db)
    return await sync_svc.sync_source(source)


@router.get("/market/search", response_model=List[MarketSearchResult])
async def search_market_symbols(
    q: str = Query(..., min_length=1, max_length=64),
    limit: int = Query(3, ge=1, le=20),
    db: AsyncSession = Depends(get_db),
):
    """Yahoo Finance 股票代码搜索。"""
    from app.services.settings_service import EffectiveSettings

    effective = await EffectiveSettings.load(db)
    rows = await MarketDataService(db=db, effective=effective).search_market(q, limit=limit)
    return [
        MarketSearchResult(
            symbol=row["symbol"],
            name=row["name"],
            exchange=row.get("exchange", ""),
            quoteType=row.get("quoteType", ""),
        )
        for row in rows
    ]


@router.get("/instruments/{symbol}/chart", response_model=TrInstrumentChartResponse)
async def get_tr_instrument_chart(
    symbol: str,
    range: str = Query("1d", pattern="^(1d|1w|1m|1y|max)$"),
    name: Optional[str] = Query(None, max_length=255),
    db: AsyncSession = Depends(get_db),
):
    """历史走势：正股 Yahoo；衍生品 TR aggregateHistory。"""
    from app.models import AssetSource
    from app.services.market_data_service import is_isin
    from app.services.portfolio_analytics_service import PortfolioAnalyticsService
    from app.services.settings_service import EffectiveSettings

    effective = await EffectiveSettings.load(db)
    sym = symbol.upper()
    display_name = name
    asset_class = None
    if is_isin(sym):
        analytics = PortfolioAnalyticsService(db)
        txs = await analytics._load_transactions(AssetSource.TRADE_REPUBLIC, sym)
        if txs:
            display_name = display_name or txs[0].name
            asset_class = PortfolioAnalyticsService._infer_asset_class(
                txs[0].name, txs[0].metadata_json
            )
    market = MarketDataService(db=db, effective=effective)
    data = await MarketFacade(market).get_chart(
        symbol,
        range,
        name=display_name,
        asset_class=asset_class,
    )
    return TrInstrumentChartResponse(**data)


@router.get("/tr-dashboard", response_model=TrDashboardResponse)
async def get_tr_dashboard(
    history_days: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
):
    """看板：持仓 + Watchlist（持仓按成本算浮盈，衍生品走 TR）。"""
    svc = TrDashboardService(db)
    data = await svc.get_dashboard(history_days=history_days)
    return TrDashboardResponse(**data)


@router.get("/tr-watchlist", response_model=List[TrWatchlistItem])
async def get_tr_watchlist(db: AsyncSession = Depends(get_db)):
    svc = TrDashboardService(db)
    return [TrWatchlistItem(**item) for item in await svc.get_watchlist()]


@router.post("/tr-watchlist", response_model=List[TrWatchlistItem])
async def add_tr_watchlist_item(
    body: TrWatchlistUpdate,
    db: AsyncSession = Depends(get_db),
):
    svc = TrDashboardService(db)
    items = await svc.add_watchlist_item(body.symbol, body.name or None)
    return [TrWatchlistItem(**item) for item in items]


@router.delete("/tr-watchlist/{symbol}", response_model=List[TrWatchlistItem])
async def remove_tr_watchlist_item(symbol: str, db: AsyncSession = Depends(get_db)):
    svc = TrDashboardService(db)
    items = await svc.remove_watchlist_item(symbol)
    return [TrWatchlistItem(**item) for item in items]
