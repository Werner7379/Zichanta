"""API 路由 — 德意志银行（手动录入 + CSV 导入）。"""

import csv
import io

from typing import List

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import AssetSource
from app.schemas import (
    CsvImportResult,
    DedupeResult,
    DeutscheBankAccountCreate,
    DeutscheBankStatus,
    ManualAssetOut,
    PdfImportResult,
    PortfolioTransactionOut,
    SyncResult,
)
from app.services.asset_service import AssetService
from app.services.deutsche_bank_service import DeutscheBankService
from app.services.net_worth_service import NetWorthService
from app.services.sync_service import SyncService
from app.services.transaction_dedupe_service import TransactionDedupeService

router = APIRouter(prefix="/integrations/deutsche-bank", tags=["德意志银行"])


async def _dedupe_after_import(db: AsyncSession) -> int:
    removed, _ = await TransactionDedupeService(db).dedupe_source(AssetSource.DEUTSCHE_BANK)
    return removed


def _read_csv_rows(content: bytes) -> List[dict]:
    text = content.decode("utf-8-sig")
    delimiter = ";" if text.count(";") > text.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    return list(reader)


@router.get("/status", response_model=DeutscheBankStatus)
async def deutsche_bank_status(db: AsyncSession = Depends(get_db)):
    """获取德银手动/CSV 模式状态。"""
    svc = DeutscheBankService(db)
    data = await svc.get_status()
    return DeutscheBankStatus(**data)


@router.get("/accounts", response_model=List[ManualAssetOut])
async def list_deutsche_bank_accounts(db: AsyncSession = Depends(get_db)):
    """获取德银账户余额列表。"""
    svc = DeutscheBankService(db)
    asset_svc = AssetService(db)
    entries = await svc.list_accounts()
    return [asset_svc.entry_to_out(e) for e in entries]


@router.post("/accounts", response_model=ManualAssetOut)
async def upsert_deutsche_bank_account(
    data: DeutscheBankAccountCreate,
    db: AsyncSession = Depends(get_db),
):
    """录入或更新德银账户余额（如 Girokonto、Tagesgeld）。"""
    svc = DeutscheBankService(db)
    entry = await svc.upsert_account(
        name=data.name,
        value=data.value,
        currency=data.currency,
        note=data.note,
    )
    sync_svc = SyncService(db)
    await sync_svc.sync_source(AssetSource.DEUTSCHE_BANK)
    return AssetService(db).entry_to_out(entry)


@router.post("/import-pdf", response_model=PdfImportResult)
async def import_deutsche_bank_pdf(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """上传德银 PDF（Kontoauszug / Umsätze），自动解析并导入交易。"""
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        return PdfImportResult(
            imported=0,
            skipped=0,
            errors=["请上传 .pdf 文件"],
            warnings=["仅支持 PDF 格式"],
        )

    content = await file.read()
    svc = DeutscheBankService(db)
    imported, skipped, errors, meta = await svc.import_umsaetze_pdf(content)

    if imported > 0 or meta.get("balance_updated"):
        sync_svc = SyncService(db)
        await sync_svc.sync_source(AssetSource.DEUTSCHE_BANK)
        await NetWorthService(db).create_snapshot()
        await _dedupe_after_import(db)

    return PdfImportResult(
        imported=imported,
        skipped=skipped,
        errors=errors,
        format=meta.get("format", "unknown"),
        transactions_parsed=meta.get("transactions_parsed", 0),
        warnings=meta.get("warnings", []),
        balance_updated=meta.get("balance_updated", False),
    )


@router.post("/import-pdf/batch", response_model=List[PdfImportResult])
async def import_deutsche_bank_pdf_batch(
    files: List[UploadFile] = File(...),
    db: AsyncSession = Depends(get_db),
):
    """批量上传德银 PDF，逐个解析导入（可累积多年历史）。"""
    svc = DeutscheBankService(db)
    sync_svc = SyncService(db)
    net_worth = NetWorthService(db)
    results: List[PdfImportResult] = []
    any_imported = False

    for file in files:
        if not file.filename or not file.filename.lower().endswith(".pdf"):
            results.append(
                PdfImportResult(
                    imported=0,
                    skipped=0,
                    errors=[f"{file.filename or '未知文件'}: 不是 PDF"],
                    warnings=[],
                )
            )
            continue

        content = await file.read()
        imported, skipped, errors, meta = await svc.import_umsaetze_pdf(content)
        if imported > 0 or meta.get("balance_updated"):
            any_imported = True
        results.append(
            PdfImportResult(
                imported=imported,
                skipped=skipped,
                errors=errors,
                format=meta.get("format", "unknown"),
                transactions_parsed=meta.get("transactions_parsed", 0),
                warnings=meta.get("warnings", []),
                balance_updated=meta.get("balance_updated", False),
            )
        )

    if any_imported:
        await sync_svc.sync_source(AssetSource.DEUTSCHE_BANK)
        await net_worth.create_snapshot()
        await _dedupe_after_import(db)

    return results


@router.post("/import-csv/umsaetze", response_model=CsvImportResult)
async def import_deutsche_bank_umsaetze(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """导入德银网银 Umsätze CSV（含 Buchungstag、Betrag、Saldo 等列）。"""
    content = await file.read()
    rows = _read_csv_rows(content)

    svc = DeutscheBankService(db)
    imported, skipped, errors = await svc.import_umsaetze_csv(rows)

    if imported > 0:
        sync_svc = SyncService(db)
        await sync_svc.sync_source(AssetSource.DEUTSCHE_BANK)
        await NetWorthService(db).create_snapshot()
        await _dedupe_after_import(db)

    return CsvImportResult(imported=imported, skipped=skipped, errors=errors)


@router.post("/import-csv/balance-history", response_model=CsvImportResult)
async def import_deutsche_bank_balance_history(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """导入余额历史 CSV：date,account,balance,currency（同时写入交易历史）。"""
    content = await file.read()
    rows = _read_csv_rows(content)

    svc = DeutscheBankService(db)
    imported, skipped, errors = await svc.import_balance_history_csv(rows)

    if imported > 0:
        sync_svc = SyncService(db)
        await sync_svc.sync_source(AssetSource.DEUTSCHE_BANK)
        await NetWorthService(db).create_snapshot()
        await _dedupe_after_import(db)

    return CsvImportResult(imported=imported, skipped=skipped, errors=errors)


@router.post("/dedupe", response_model=DedupeResult)
async def dedupe_deutsche_bank_transactions(db: AsyncSession = Depends(get_db)):
    """清理重复的德银交易记录（保留最早一条）。"""
    svc = DeutscheBankService(db)
    removed, kept = await svc.dedupe_transactions()
    if removed > 0:
        sync_svc = SyncService(db)
        await sync_svc.sync_source(AssetSource.DEUTSCHE_BANK)
        await NetWorthService(db).create_snapshot()
    return DedupeResult(
        removed=removed,
        kept=kept,
        message=f"已删除 {removed} 条重复，保留 {kept} 条",
    )


@router.get("/transactions", response_model=List[PortfolioTransactionOut])
async def list_deutsche_bank_transactions(
    db: AsyncSession = Depends(get_db),
):
    """获取德银 CSV/PDF 导入的交易历史。"""
    from app.services.portfolio_service import PortfolioService

    svc = PortfolioService(db)
    return await svc.get_transactions(AssetSource.DEUTSCHE_BANK)


@router.post("/sync", response_model=SyncResult)
async def sync_deutsche_bank(db: AsyncSession = Depends(get_db)):
    """同步德银手动账户到净资产。"""
    sync_svc = SyncService(db)
    return await sync_svc.sync_source(AssetSource.DEUTSCHE_BANK)
