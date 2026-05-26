"""交易 CSV 导出服务。"""

import csv
import io
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AssetSource, PortfolioTransaction, TransactionType


SOURCE_LABELS = {
    AssetSource.DEUTSCHE_BANK: "deutsche_bank",
    AssetSource.PAYPAL: "paypal",
    AssetSource.TRADE_REPUBLIC: "trade_republic",
}

CSV_HEADERS = [
    "executed_at",
    "source",
    "transaction_type",
    "name",
    "symbol",
    "quantity",
    "price",
    "total_amount",
    "currency",
    "fees",
    "taxes",
    "external_id",
]


class TransactionExportService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_transactions(
        self,
        source: AssetSource,
        start_date=None,
        end_date=None,
    ) -> List[PortfolioTransaction]:
        stmt = (
            select(PortfolioTransaction)
            .where(PortfolioTransaction.source == source)
            .order_by(PortfolioTransaction.executed_at.desc())
        )
        if start_date is not None:
            stmt = stmt.where(PortfolioTransaction.executed_at >= start_date)
        if end_date is not None:
            stmt = stmt.where(PortfolioTransaction.executed_at <= end_date)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def export_csv(
        self,
        source: AssetSource,
        start_date=None,
        end_date=None,
    ) -> str:
        transactions = await self.list_transactions(source, start_date, end_date)
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(CSV_HEADERS)
        for tx in transactions:
            writer.writerow([
                tx.executed_at.isoformat(),
                source.value,
                tx.transaction_type.value,
                tx.name,
                tx.symbol,
                str(tx.quantity),
                str(tx.price),
                str(tx.total_amount),
                tx.currency,
                str(tx.fees),
                str(tx.taxes),
                tx.external_id or "",
            ])
        return buffer.getvalue()

    @staticmethod
    def filename(source: AssetSource) -> str:
        return f"{source.value}_transactions.csv"
