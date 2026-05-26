"""德意志银行服务 — 手动录入与 CSV 历史导入。"""

import hashlib
import logging
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.integrations.deutsche_bank_manual import DEUTSCHE_BANK_CATEGORY_NAME
from app.models import (
    AssetSource,
    AssetType,
    BalanceHistoryPoint,
    PortfolioTransaction,
    TransactionType,
)
from app.schemas import CategoryCreate, ManualAssetCreate
from app.services.asset_service import AssetService
from app.services.category_service import CategoryService
from app.services.deutsche_bank_pdf_parser import parse_deutsche_bank_pdf
from app.services.fx_service import FxService

logger = logging.getLogger(__name__)

_DB_HEADER_ALIASES = {
    "buchungstag": "booking_date",
    "bookingdate": "booking_date",
    "datum": "booking_date",
    "date": "booking_date",
    "wertstellung": "value_date",
    "valuedate": "value_date",
    "umsatzart": "tx_type",
    "transactiontype": "tx_type",
    "beguenstigterzahlungspflichtiger": "counterparty",
    "beneficiarypayer": "counterparty",
    "verwendungszweck": "purpose",
    "purpose": "purpose",
    "iban": "iban",
    "bic": "bic",
    "betrag": "amount",
    "amount": "amount",
    "betrageur": "amount",
    "amounteur": "amount",
    "waehrung": "currency",
    "currency": "currency",
    "saldo": "balance",
    "saldonachbuchung": "balance",
    "balanceafterbooking": "balance",
    "balance": "balance",
    "saldo(eur)": "balance",
    "konto": "account",
    "account": "account",
    "accountname": "account",
    "kontoname": "account",
}


class DeutscheBankService:
    """德银 CSV 导入与手动账户管理。"""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.fx = FxService(db)
        self.asset_service = AssetService(db)
        self.category_service = CategoryService(db)

    async def get_or_create_category(self):
        from app.models import AssetCategory

        stmt = select(AssetCategory).where(AssetCategory.name == DEUTSCHE_BANK_CATEGORY_NAME)
        result = await self.db.execute(stmt)
        category = result.scalar_one_or_none()
        if category:
            return category
        return await self.category_service.create_category(
            CategoryCreate(name=DEUTSCHE_BANK_CATEGORY_NAME, description="德意志银行账户（手动/CSV）")
        )

    async def list_accounts(self):
        from app.models import AssetCategory

        stmt = (
            select(AssetCategory)
            .options(selectinload(AssetCategory.entries))
            .where(AssetCategory.name == DEUTSCHE_BANK_CATEGORY_NAME)
        )
        result = await self.db.execute(stmt)
        category = result.scalar_one_or_none()
        if not category:
            return []
        return await self.category_service.get_latest_entries(category.id)

    async def upsert_account(
        self,
        name: str,
        value: Decimal,
        currency: str = "EUR",
        note: Optional[str] = None,
    ):
        category = await self.get_or_create_category()
        entry = await self.asset_service.upsert_manual_entry(
            ManualAssetCreate(
                category_id=category.id,
                asset_type=AssetType.CASH,
                name=name,
                value=value,
                currency=currency,
                note=note,
            )
        )
        return entry

    async def get_status(self) -> dict:
        accounts = await self.list_accounts()
        tx_count = (
            await self.db.execute(
                select(func.count())
                .select_from(PortfolioTransaction)
                .where(PortfolioTransaction.source == AssetSource.DEUTSCHE_BANK)
            )
        ).scalar_one()
        balance_count = (
            await self.db.execute(
                select(func.count())
                .select_from(BalanceHistoryPoint)
                .where(BalanceHistoryPoint.source == AssetSource.DEUTSCHE_BANK)
            )
        ).scalar_one()
        rates = await self.fx.get_rates()
        total_eur = Decimal("0")
        for entry in accounts:
            total_eur += self.fx.to_eur(entry.value, entry.currency, rates)

        return {
            "mode": "manual",
            "account_count": len(accounts),
            "transaction_count": tx_count,
            "balance_history_count": balance_count,
            "total_eur": total_eur.quantize(Decimal("0.01")),
            "message": "通过手动录入、PDF 或 CSV 导入维护德银数据",
        }

    async def import_umsaetze_pdf(self, content: bytes) -> Tuple[int, int, List[str], dict]:
        """解析德银 PDF 并导入交易与余额历史。"""
        parsed = parse_deutsche_bank_pdf(content)
        meta = {
            "format": parsed.format,
            "warnings": parsed.warnings,
            "transactions_parsed": len(parsed.rows),
            "iban": parsed.iban,
            "opening_balance": str(parsed.opening_balance) if parsed.opening_balance else None,
            "closing_balance": str(parsed.closing_balance) if parsed.closing_balance else None,
        }

        if not parsed.rows:
            errors = list(parsed.warnings) or ["未能从 PDF 识别任何交易"]
            return 0, 0, errors, meta

        if parsed.iban:
            for row in parsed.rows:
                row.setdefault("IBAN", parsed.iban)

        imported, skipped, errors = await self.import_umsaetze_csv(parsed.rows)

        if parsed.closing_balance and parsed.closing_balance > 0:
            await self.upsert_account(
                name="Girokonto",
                value=parsed.closing_balance,
                currency="EUR",
                note="来自 PDF Neuer Saldo（导入时自动更新）",
            )
            meta["balance_updated"] = True

        return imported, skipped, errors, meta

    async def import_umsaetze_csv(self, rows: List[dict]) -> Tuple[int, int, List[str]]:
        """导入德银 Umsätze（网银导出）CSV。"""
        imported = 0
        skipped = 0
        errors: List[str] = []
        balance_points = 0

        for idx, row in enumerate(rows, start=2):
            try:
                parsed = self._parse_umsatz_row(row)
                if parsed is None:
                    skipped += 1
                    continue

                tx_data = parsed["transaction"]
                external_id = tx_data.pop("external_id", None)
                existing = await self._find_existing_transaction(tx_data, external_id)
                if existing:
                    skipped += 1
                    continue

                self.db.add(
                    PortfolioTransaction(
                        source=AssetSource.DEUTSCHE_BANK,
                        external_id=external_id,
                        **tx_data,
                    )
                )
                imported += 1

                balance_info = parsed.get("balance")
                if balance_info:
                    currency = balance_info["currency"]
                    if currency != "EUR":
                        rates = await self.fx.get_rates()
                        balance_info["balance_eur"] = self.fx.to_eur(
                            balance_info["balance"], currency, rates
                        )
                    else:
                        balance_info["balance_eur"] = balance_info["balance"]
                    added = await self._upsert_balance_point(balance_info)
                    if added:
                        balance_points += 1
            except Exception as exc:
                errors.append(f"第 {idx} 行: {exc}")

        if imported > 0 or balance_points > 0:
            await self.db.flush()

        if balance_points > 0:
            logger.info("德银 CSV 导入 %s 条余额历史点", balance_points)

        return imported, skipped, errors

    async def dedupe_transactions(self) -> Tuple[int, int]:
        """删除重复德银交易（保留最早一条）。"""
        from app.services.transaction_dedupe_service import TransactionDedupeService

        return await TransactionDedupeService(self.db).dedupe_source(AssetSource.DEUTSCHE_BANK)

    async def _find_existing_transaction(
        self,
        tx_data: dict,
        external_id: Optional[str],
    ) -> Optional[PortfolioTransaction]:
        """查找已存在交易：external_id + 业务指纹 + 模糊名称。"""
        if external_id:
            existing = (
                await self.db.execute(
                    select(PortfolioTransaction).where(
                        PortfolioTransaction.source == AssetSource.DEUTSCHE_BANK,
                        PortfolioTransaction.external_id == external_id,
                    )
                )
            ).scalar_one_or_none()
            if existing:
                return existing

        legacy_id = self._legacy_external_id(
            "",
            tx_data["executed_at"],
            tx_data["total_amount"]
            if tx_data["transaction_type"] == TransactionType.DEPOSIT
            else -tx_data["total_amount"],
            tx_data.get("name", ""),
            "",
        )
        if legacy_id != external_id:
            existing = (
                await self.db.execute(
                    select(PortfolioTransaction).where(
                        PortfolioTransaction.source == AssetSource.DEUTSCHE_BANK,
                        PortfolioTransaction.external_id == legacy_id,
                    )
                )
            ).scalar_one_or_none()
            if existing:
                return existing

        day_start = tx_data["executed_at"].replace(hour=0, minute=0, second=0, microsecond=0)
        stmt = (
            select(PortfolioTransaction)
            .where(
                PortfolioTransaction.source == AssetSource.DEUTSCHE_BANK,
                PortfolioTransaction.executed_at >= day_start,
                PortfolioTransaction.executed_at < day_start + timedelta(days=1),
                PortfolioTransaction.total_amount == tx_data["total_amount"],
                PortfolioTransaction.transaction_type == tx_data["transaction_type"],
            )
        )
        candidates = (await self.db.execute(stmt)).scalars().all()
        for candidate in candidates:
            if self._names_match(candidate.name, tx_data.get("name", "")):
                return candidate

        return None

    @staticmethod
    def _find_matching_representative(
        tx: PortfolioTransaction,
        representatives: List[PortfolioTransaction],
    ) -> Optional[PortfolioTransaction]:
        for rep in representatives:
            if (
                tx.executed_at.date() == rep.executed_at.date()
                and tx.total_amount == rep.total_amount
                and tx.transaction_type == rep.transaction_type
                and DeutscheBankService._names_match(tx.name, rep.name)
            ):
                return rep
        return None

    @staticmethod
    def _normalize_fingerprint_text(text: str) -> str:
        text = (text or "").lower().strip()
        text = re.sub(r"\s+", " ", text)
        return text[:120]

    @staticmethod
    def _names_match(name_a: str, name_b: str) -> bool:
        a = DeutscheBankService._normalize_fingerprint_text(name_a)
        b = DeutscheBankService._normalize_fingerprint_text(name_b)
        if not a or not b:
            return False
        if a == b:
            return True
        shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
        if shorter in longer and len(shorter) >= min(16, int(len(longer) * 0.55)):
            return True
        return False

    async def import_balance_history_csv(self, rows: List[dict]) -> Tuple[int, int, List[str]]:
        """导入余额快照 CSV：date,account,balance,currency，并生成相邻快照间的交易记录。"""
        imported = 0
        skipped = 0
        errors: List[str] = []
        snapshots: List[dict] = []

        for idx, row in enumerate(rows, start=2):
            try:
                normalized = self._normalize_row(row)
                date_raw = (
                    normalized.get("date")
                    or normalized.get("bookingdate")
                    or normalized.get("snapshotat")
                    or normalized.get("datum")
                )
                account = (
                    normalized.get("account")
                    or normalized.get("accountname")
                    or normalized.get("konto")
                    or "Girokonto"
                )
                balance_raw = normalized.get("balance") or normalized.get("saldo")
                if not date_raw or not balance_raw:
                    skipped += 1
                    continue

                currency = (normalized.get("currency") or normalized.get("waehrung") or "EUR").upper()[:3]
                balance = self._parse_decimal(balance_raw)
                snapshot_at = self._parse_datetime(date_raw)
                rates = await self.fx.get_rates()
                balance_eur = self.fx.to_eur(balance, currency, rates)
                external_id = f"balance:{account}:{snapshot_at.date().isoformat()}:{balance}"

                added = await self._upsert_balance_point({
                    "account_name": account,
                    "balance": balance,
                    "currency": currency,
                    "balance_eur": balance_eur,
                    "snapshot_at": snapshot_at,
                    "external_id": external_id,
                })
                if added:
                    imported += 1
                    snapshots.append({
                        "account": account,
                        "balance": balance,
                        "currency": currency,
                        "snapshot_at": snapshot_at,
                    })
                else:
                    skipped += 1
            except Exception as exc:
                errors.append(f"第 {idx} 行: {exc}")

        if snapshots:
            tx_created, tx_skipped = await self._record_balance_delta_transactions(snapshots)
            logger.info("余额 CSV 生成 %s 条交易记录（跳过 %s）", tx_created, tx_skipped)
            await self.db.flush()

        return imported, skipped, errors

    async def _record_balance_delta_transactions(
        self,
        snapshots: List[dict],
    ) -> Tuple[int, int]:
        """根据同一账户相邻余额快照，写入 DEPOSIT/WITHDRAWAL 交易。"""
        by_account: Dict[str, List[dict]] = {}
        for item in snapshots:
            by_account.setdefault(item["account"], []).append(item)

        created = 0
        skipped = 0
        for account, points in by_account.items():
            points.sort(key=lambda p: p["snapshot_at"])
            prev_balance: Optional[Decimal] = None
            for point in points:
                balance = point["balance"]
                if prev_balance is None:
                    prev_balance = balance
                    continue
                delta = (balance - prev_balance).quantize(Decimal("0.01"))
                prev_balance = balance
                if delta == 0:
                    continue

                tx_type = TransactionType.DEPOSIT if delta > 0 else TransactionType.WITHDRAWAL
                total = abs(delta)
                executed_at = point["snapshot_at"]
                external_id = self._build_external_id(
                    account,
                    executed_at,
                    delta,
                    "balance-delta",
                    account,
                )
                existing = (
                    await self.db.execute(
                        select(PortfolioTransaction).where(
                            PortfolioTransaction.source == AssetSource.DEUTSCHE_BANK,
                            PortfolioTransaction.external_id == external_id,
                        )
                    )
                ).scalar_one_or_none()
                if existing:
                    skipped += 1
                    continue

                self.db.add(
                    PortfolioTransaction(
                        source=AssetSource.DEUTSCHE_BANK,
                        symbol=account[:64],
                        name=f"余额变动 · {account}",
                        transaction_type=tx_type,
                        quantity=Decimal("1"),
                        price=total,
                        total_amount=total,
                        currency=point["currency"],
                        fees=Decimal("0"),
                        external_id=external_id,
                        executed_at=executed_at,
                    )
                )
                created += 1

        return created, skipped

    async def _upsert_balance_point(self, data: dict) -> bool:
        external_id = data.get("external_id")
        if external_id:
            existing = (
                await self.db.execute(
                    select(BalanceHistoryPoint).where(
                        BalanceHistoryPoint.source == AssetSource.DEUTSCHE_BANK,
                        BalanceHistoryPoint.external_id == external_id,
                    )
                )
            ).scalar_one_or_none()
            if existing:
                return False

        point = BalanceHistoryPoint(
            source=AssetSource.DEUTSCHE_BANK,
            account_name=data["account_name"],
            balance=data["balance"],
            currency=data["currency"],
            balance_eur=data["balance_eur"],
            snapshot_at=data["snapshot_at"],
            external_id=external_id,
        )
        self.db.add(point)
        return True

    def _parse_umsatz_row(self, row: dict) -> Optional[dict]:
        normalized = self._normalize_row(row)
        if not self._looks_like_db_umsatz(normalized):
            return None

        booking_raw = normalized.get("booking_date") or normalized.get("valuedate")
        amount_raw = normalized.get("amount")
        if not booking_raw or not amount_raw:
            return None

        amount = self._parse_decimal(amount_raw)
        if amount == 0:
            return None

        currency = (normalized.get("currency") or "EUR").upper()[:3]
        executed_at = self._parse_datetime(booking_raw)
        iban = (normalized.get("iban") or "").strip()
        counterparty = (normalized.get("counterparty") or "").strip()
        purpose = (normalized.get("purpose") or "").strip()
        tx_kind = (normalized.get("tx_type") or "").strip()

        account_label = self._account_label(iban, counterparty)
        name_parts = [p for p in (counterparty, purpose, tx_kind) if p]
        name = " — ".join(name_parts)[:255] if name_parts else tx_kind or "银行交易"

        tx_type = TransactionType.DEPOSIT if amount > 0 else TransactionType.WITHDRAWAL
        total = abs(amount).quantize(Decimal("0.01"))

        external_id = self._build_external_id(
            iban, executed_at, amount, purpose, counterparty
        )

        result = {
            "transaction": {
                "symbol": account_label,
                "name": name,
                "transaction_type": tx_type,
                "quantity": Decimal("1"),
                "price": total,
                "total_amount": total,
                "currency": currency,
                "fees": Decimal("0"),
                "external_id": external_id,
                "executed_at": executed_at,
            }
        }

        balance_raw = normalized.get("balance")
        if balance_raw:
            balance = self._parse_decimal(balance_raw)
            result["balance"] = {
                "account_name": account_label,
                "balance": balance,
                "currency": currency,
                "balance_eur": balance,
                "snapshot_at": executed_at,
                "external_id": f"saldo:{external_id}",
            }

        return result

    @staticmethod
    def _looks_like_db_umsatz(row: dict) -> bool:
        has_date = "booking_date" in row or "valuedate" in row
        has_amount = "amount" in row
        return has_date and has_amount

    @staticmethod
    def _normalize_row(row: dict) -> dict:
        normalized: Dict[str, str] = {}
        for key, value in row.items():
            if not key:
                continue
            clean_key = re.sub(r"[\s_\-/().]+", "", key.strip().lower())
            alias = _DB_HEADER_ALIASES.get(clean_key, clean_key)
            normalized[alias] = (value or "").strip()
        return normalized

    @staticmethod
    def _account_label(iban: str, counterparty: str) -> str:
        if iban and len(iban) >= 4:
            return f"DE…{iban[-4:]}"
        if counterparty:
            return counterparty[:32]
        return "Girokonto"

    @staticmethod
    def _stable_external_id(
        executed_at: datetime,
        tx_type: TransactionType,
        signed_amount: Decimal,
        purpose: str,
        counterparty: str,
    ) -> str:
        """稳定指纹：仅日期+金额+用途，不受 IBAN/时间戳精度影响。"""
        date_key = executed_at.date().isoformat()
        amount_key = str(signed_amount.quantize(Decimal("0.01")))
        label = (purpose or "").strip() or (counterparty or "").strip() or "银行交易"
        text_key = DeutscheBankService._normalize_fingerprint_text(label)
        raw = f"{date_key}|{amount_key}|{text_key}"
        return hashlib.sha256(raw.encode()).hexdigest()[:32]

    @staticmethod
    def _legacy_external_id(
        iban: str,
        executed_at: datetime,
        amount: Decimal,
        purpose: str,
        counterparty: str,
    ) -> str:
        """旧版指纹（兼容已导入数据的去重检查）。"""
        raw = f"{iban}|{executed_at.isoformat()}|{amount}|{purpose}|{counterparty}"
        return hashlib.sha256(raw.encode()).hexdigest()[:32]

    @staticmethod
    def _build_external_id(
        iban: str,
        executed_at: datetime,
        amount: Decimal,
        purpose: str,
        counterparty: str,
    ) -> str:
        return DeutscheBankService._stable_external_id(
            executed_at,
            TransactionType.DEPOSIT if amount > 0 else TransactionType.WITHDRAWAL,
            amount,
            purpose,
            counterparty,
        )

    @staticmethod
    def _parse_decimal(value: str) -> Decimal:
        cleaned = value.strip().replace(" ", "").replace("€", "").replace("EUR", "")
        if cleaned.startswith("(") and cleaned.endswith(")"):
            cleaned = f"-{cleaned[1:-1]}"
        if "," in cleaned and "." in cleaned:
            cleaned = cleaned.replace(".", "").replace(",", ".")
        elif "," in cleaned:
            cleaned = cleaned.replace(",", ".")
        try:
            return Decimal(cleaned)
        except InvalidOperation as exc:
            raise ValueError(f"无法解析数字: {value}") from exc

    @staticmethod
    def _parse_datetime(value: str) -> datetime:
        value = value.strip()
        formats = [
            "%d.%m.%Y %H:%M:%S",
            "%d.%m.%Y %H:%M",
            "%d.%m.%Y",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d",
            "%d/%m/%Y",
        ]
        for fmt in formats:
            try:
                dt = datetime.strptime(value, fmt)
                if dt.tzinfo is None:
                    return dt.replace(tzinfo=timezone.utc)
                return dt
            except ValueError:
                continue
        raise ValueError(f"无法解析日期: {value}")
