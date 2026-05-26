"""统一交易 API — 列表、CSV 导出、去重。"""

from datetime import date, datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import AssetSource
from app.schemas import DedupeResult, PortfolioTransactionOut
from app.services.portfolio_service import PortfolioService
from app.services.transaction_dedupe_service import TransactionDedupeService
from app.services.transaction_export_service import TransactionExportService

router = APIRouter(prefix="/transactions", tags=["交易历史"])


def _parse_date(value: Optional[date], *, end_of_day: bool = False) -> Optional[datetime]:
    if value is None:
        return None
    dt = datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    if end_of_day:
        return dt.replace(hour=23, minute=59, second=59)
    return dt


@router.get("", response_model=List[PortfolioTransactionOut])
async def list_transactions(
    source: AssetSource = Query(..., description="deutsche_bank | paypal | trade_republic"),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """获取指定来源的全部交易记录（可按日期筛选）。"""
    export_svc = TransactionExportService(db)
    txs = await export_svc.list_transactions(
        source,
        _parse_date(start_date),
        _parse_date(end_date, end_of_day=True),
    )
    return [PortfolioTransactionOut.model_validate(t) for t in txs]


@router.get("/export")
async def export_transactions_csv(
    source: AssetSource = Query(...),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """导出交易记录为 CSV（PDF/CSV 导入的数据均可下载）。"""
    export_svc = TransactionExportService(db)
    csv_text = await export_svc.export_csv(
        source,
        _parse_date(start_date),
        _parse_date(end_date, end_of_day=True),
    )
    filename = TransactionExportService.filename(source)
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/dedupe", response_model=DedupeResult)
async def dedupe_transactions(
    source: AssetSource = Query(...),
    db: AsyncSession = Depends(get_db),
):
    """自动检测并删除重复交易（保留最早一条）。"""
    dedupe_svc = TransactionDedupeService(db)
    removed, kept = await dedupe_svc.dedupe_source(source)
    return DedupeResult(
        removed=removed,
        kept=kept,
        message=f"已删除 {removed} 条重复，保留 {kept} 条",
    )


@router.post("/dedupe-all")
async def dedupe_all_transactions(db: AsyncSession = Depends(get_db)):
    """对所有 CSV/API 来源执行去重。"""
    dedupe_svc = TransactionDedupeService(db)
    results = await dedupe_svc.dedupe_all()
    total_removed = sum(v["removed"] for v in results.values())
    return {"results": results, "total_removed": total_removed}
