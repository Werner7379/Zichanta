"""交易去重服务 — 适用于德银 / PayPal / Trade Republic 等来源。"""

import hashlib
import re
from datetime import timedelta
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AssetSource, PortfolioTransaction, TransactionType


class TransactionDedupeService:
    """按 external_id 与业务指纹清理重复交易。"""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def dedupe_source(self, source: AssetSource) -> Tuple[int, int]:
        stmt = (
            select(PortfolioTransaction)
            .where(PortfolioTransaction.source == source)
            .order_by(PortfolioTransaction.id.asc())
        )
        transactions = (await self.db.execute(stmt)).scalars().all()

        representatives: List[PortfolioTransaction] = []
        removed = 0

        for tx in transactions:
            if self._find_matching_representative(tx, representatives) is not None:
                await self.db.delete(tx)
                removed += 1
                continue

            stable_id = self.stable_external_id(tx)
            if stable_id:
                tx.external_id = stable_id
            representatives.append(tx)

        if removed > 0:
            await self.db.flush()

        return removed, len(representatives)

    async def dedupe_all(self) -> Dict[str, Dict[str, int]]:
        results: Dict[str, Dict[str, int]] = {}
        for source in (
            AssetSource.DEUTSCHE_BANK,
            AssetSource.TRADE_REPUBLIC,
        ):
            removed, kept = await self.dedupe_source(source)
            if removed > 0 or kept > 0:
                results[source.value] = {"removed": removed, "kept": kept}
        return results

    @staticmethod
    def _find_matching_representative(
        tx: PortfolioTransaction,
        representatives: List[PortfolioTransaction],
    ) -> Optional[PortfolioTransaction]:
        if tx.external_id:
            for rep in representatives:
                if rep.external_id and rep.external_id == tx.external_id:
                    return rep

        for rep in representatives:
            if not TransactionDedupeService._same_business_key(tx, rep):
                continue
            if TransactionDedupeService._names_match(tx.name, rep.name):
                return rep
            if tx.source == AssetSource.TRADE_REPUBLIC and tx.symbol == rep.symbol:
                return rep
        return None

    @staticmethod
    def _same_business_key(a: PortfolioTransaction, b: PortfolioTransaction) -> bool:
        return (
            a.executed_at.date() == b.executed_at.date()
            and a.total_amount == b.total_amount
            and a.transaction_type == b.transaction_type
            and a.currency == b.currency
        )

    @staticmethod
    def normalize_fingerprint_text(text: str) -> str:
        text = (text or "").lower().strip()
        text = re.sub(r"\s+", " ", text)
        return text[:120]

    @staticmethod
    def _names_match(name_a: str, name_b: str) -> bool:
        a = TransactionDedupeService.normalize_fingerprint_text(name_a)
        b = TransactionDedupeService.normalize_fingerprint_text(name_b)
        if not a or not b:
            return False
        if a == b:
            return True
        shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
        if shorter in longer and len(shorter) >= min(16, int(len(longer) * 0.55)):
            return True
        return False

    @classmethod
    def stable_external_id(cls, tx: PortfolioTransaction) -> Optional[str]:
        if tx.external_id and len(tx.external_id) >= 12:
            if tx.source == AssetSource.PAYPAL and not tx.external_id.startswith("balance:"):
                return tx.external_id
            if tx.source == AssetSource.TRADE_REPUBLIC and tx.external_id:
                return tx.external_id

        signed = tx.total_amount
        if tx.transaction_type in (TransactionType.WITHDRAWAL, TransactionType.SELL, TransactionType.FEE):
            signed = -abs(tx.total_amount)
        elif tx.transaction_type in (TransactionType.DEPOSIT, TransactionType.DIVIDEND, TransactionType.BUY):
            signed = abs(tx.total_amount)

        date_key = tx.executed_at.date().isoformat()
        amount_key = str(signed.quantize(Decimal("0.01")))
        label = cls.normalize_fingerprint_text(tx.name)
        symbol = cls.normalize_fingerprint_text(tx.symbol)
        raw = f"{tx.source.value}|{date_key}|{amount_key}|{tx.transaction_type.value}|{symbol}|{label}"
        return hashlib.sha256(raw.encode()).hexdigest()[:32]

    @staticmethod
    def day_bounds(executed_at):
        day_start = executed_at.replace(hour=0, minute=0, second=0, microsecond=0)
        return day_start, day_start + timedelta(days=1)
