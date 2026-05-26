"""投资组合引擎 — 从交易历史重建持仓并估值。"""

import logging
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Optional, Tuple

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import (
    AssetSource,
    AssetType,
    PortfolioOverride,
    PortfolioPosition,
    PortfolioTransaction,
    TransactionType,
)
from app.schemas import (
    PortfolioOverrideCreate,
    PortfolioPositionOut,
    PortfolioSummary,
    PortfolioTransactionCreate,
    PortfolioTransactionOut,
)
from app.services.fx_service import FxService

logger = logging.getLogger(__name__)

_ISIN_RE = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")

# pytr / TR 德文 CSV 表头 → 标准字段
_CSV_HEADER_ALIASES: dict[str, str] = {
    "datum": "date",
    "zeitpunkt": "date",
    "typ": "type",
    "art": "type",
    "wert": "value",
    "betrag": "value",
    "notiz": "note",
    "beschreibung": "note",
    "anzahl": "shares",
    "stück": "shares",
    "stueck": "shares",
    "gebühren": "fees",
    "gebuhren": "fees",
    "provision": "fees",
    "steuern": "taxes",
    "instrument": "instrument",
    "kurs": "rate",
    "preis": "rate",
    "id": "id",
}


class PortfolioService:
    """Trade Republic 等投资组合的重建与估值服务。"""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.fx = FxService(db)
        self.settings = get_settings()

    async def add_transaction(self, data: PortfolioTransactionCreate) -> PortfolioTransaction:
        """添加一条投资组合交易记录。"""
        total = data.quantity * data.price
        tx = PortfolioTransaction(
            source=AssetSource.TRADE_REPUBLIC,
            symbol=data.symbol.upper(),
            name=data.name,
            transaction_type=data.transaction_type,
            quantity=data.quantity,
            price=data.price,
            total_amount=total,
            currency=data.currency,
            fees=data.fees,
            taxes=data.taxes,
            external_id=data.external_id,
            executed_at=data.executed_at,
        )
        self.db.add(tx)
        await self.db.flush()
        if data.source != AssetSource.TRADE_REPUBLIC:
            await self.rebuild_positions(data.source)
        return tx

    async def get_transactions(self, source: AssetSource = AssetSource.TRADE_REPUBLIC) -> List[PortfolioTransactionOut]:
        """获取交易历史。"""
        stmt = (
            select(PortfolioTransaction)
            .where(PortfolioTransaction.source == source)
            .order_by(PortfolioTransaction.executed_at.desc())
        )
        result = await self.db.execute(stmt)
        return [PortfolioTransactionOut.model_validate(t) for t in result.scalars().all()]

    async def rebuild_positions(self, source: AssetSource = AssetSource.TRADE_REPUBLIC) -> List[PortfolioPosition]:
        """从交易历史重建持仓台账。"""
        stmt = (
            select(PortfolioTransaction)
            .where(PortfolioTransaction.source == source)
            .order_by(PortfolioTransaction.executed_at.asc())
        )
        result = await self.db.execute(stmt)
        transactions = result.scalars().all()

        # 按 symbol 聚合持仓
        ledger: Dict[str, dict] = {}

        for tx in transactions:
            sym = tx.symbol
            if sym not in ledger:
                ledger[sym] = {
                    "name": tx.name,
                    "quantity": Decimal("0"),
                    "total_cost": Decimal("0"),
                    "currency": tx.currency,
                }

            if tx.transaction_type == TransactionType.BUY:
                ledger[sym]["quantity"] += tx.quantity
                ledger[sym]["total_cost"] += tx.total_amount + tx.fees
            elif tx.transaction_type == TransactionType.SELL:
                if ledger[sym]["quantity"] > 0:
                    avg = ledger[sym]["total_cost"] / ledger[sym]["quantity"]
                    ledger[sym]["quantity"] -= tx.quantity
                    ledger[sym]["total_cost"] -= avg * tx.quantity
                    if ledger[sym]["quantity"] <= 0:
                        ledger[sym]["quantity"] = Decimal("0")
                        ledger[sym]["total_cost"] = Decimal("0")

        # 清除旧持仓并写入新持仓
        from sqlalchemy import delete
        await self.db.execute(
            delete(PortfolioPosition).where(PortfolioPosition.source == source)
        )

        positions: List[PortfolioPosition] = []
        for sym, data in ledger.items():
            if data["quantity"] <= 0:
                continue
            avg_cost = data["total_cost"] / data["quantity"] if data["quantity"] > 0 else Decimal("0")
            pos = PortfolioPosition(
                source=source,
                symbol=sym,
                name=data["name"],
                quantity=data["quantity"],
                avg_cost=avg_cost.quantize(Decimal("0.0001")),
                currency=data["currency"],
            )
            self.db.add(pos)
            positions.append(pos)

        await self.db.flush()
        await self.update_market_prices(source)
        return positions

    async def fetch_market_price(self, symbol: str) -> Optional[Decimal]:
        """从外部 API 获取标的最新市场价格。"""
        if not self.settings.market_price_api_key:
            logger.warning("未配置市场价格 API 密钥，跳过 %s 价格获取", symbol)
            return None

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(
                    self.settings.market_price_api_url,
                    params={
                        "function": "GLOBAL_QUOTE",
                        "symbol": symbol,
                        "apikey": self.settings.market_price_api_key,
                    },
                )
                response.raise_for_status()
                data = response.json()

            quote = data.get("Global Quote", {})
            price_str = quote.get("05. price")
            if price_str:
                return Decimal(price_str)
        except Exception as e:
            logger.error("获取 %s 市场价格失败: %s", symbol, e)

        return None

    async def update_market_prices(self, source: AssetSource = AssetSource.TRADE_REPUBLIC) -> None:
        """更新所有持仓的市场价格与市值。"""
        stmt = select(PortfolioPosition).where(PortfolioPosition.source == source)
        result = await self.db.execute(stmt)
        positions = result.scalars().all()

        for pos in positions:
            price = await self.fetch_market_price(pos.symbol)
            if price is not None:
                pos.current_price = price
                pos.market_value = (pos.quantity * price).quantize(Decimal("0.0001"))

        await self.db.flush()

    async def get_positions(self, source: AssetSource = AssetSource.TRADE_REPUBLIC) -> List[PortfolioPositionOut]:
        """获取当前持仓列表。"""
        stmt = select(PortfolioPosition).where(PortfolioPosition.source == source)
        result = await self.db.execute(stmt)
        return [PortfolioPositionOut.model_validate(p) for p in result.scalars().all()]

    async def set_override(self, data: PortfolioOverrideCreate) -> PortfolioOverride:
        """设置投资组合手动覆盖总值。"""
        await self.db.execute(
            update(PortfolioOverride)
            .where(PortfolioOverride.source == data.source)
            .values(is_active=False)
        )
        override = PortfolioOverride(
            source=data.source,
            total_value=data.total_value,
            currency=data.currency,
            note=data.note,
            is_active=True,
        )
        self.db.add(override)
        await self.db.flush()
        return override

    async def get_active_override(self, source: AssetSource) -> Optional[PortfolioOverride]:
        """获取当前生效的手动覆盖。"""
        stmt = (
            select(PortfolioOverride)
            .where(PortfolioOverride.source == source, PortfolioOverride.is_active.is_(True))
            .order_by(PortfolioOverride.created_at.desc())
            .limit(1)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_portfolio_summary(
        self,
        source: AssetSource = AssetSource.TRADE_REPUBLIC,
        cash_balance: Optional[Decimal] = None,
    ) -> PortfolioSummary:
        """获取投资组合汇总，含手动覆盖逻辑。"""
        positions = await self.get_positions(source)
        override = await self.get_active_override(source)

        total_market = sum(
            (p.market_value or p.quantity * p.avg_cost for p in positions),
            Decimal("0"),
        )

        if cash_balance:
            total_market += cash_balance

        effective = total_market
        if override:
            rates = await self.fx.get_rates()
            effective = self.fx.to_eur(override.total_value, override.currency, rates)

        return PortfolioSummary(
            positions=positions,
            cash_balance=cash_balance,
            total_market_value=total_market,
            override_active=override is not None,
            override_value=override.total_value if override else None,
            effective_total=effective,
        )

    async def export_as_normalized_assets(
        self,
        source: AssetSource = AssetSource.TRADE_REPUBLIC,
        cash_balance: Optional[Decimal] = None,
    ) -> List[dict]:
        """将投资组合导出为归一化资产格式。"""
        summary = await self.get_portfolio_summary(source, cash_balance)
        assets: List[dict] = []

        if summary.override_active and summary.override_value:
            override = await self.get_active_override(source)
            assets.append({
                "asset_type": AssetType.STOCK,
                "name": "Trade Republic 投资组合（手动覆盖）",
                "value": summary.override_value,
                "currency": override.currency if override else "EUR",
                "symbol": "TR_PORTFOLIO",
                "metadata": {"override": True},
            })
        else:
            for pos in summary.positions:
                value = pos.market_value or pos.quantity * pos.avg_cost
                assets.append({
                    "asset_type": AssetType.STOCK,
                    "name": pos.name,
                    "value": value,
                    "currency": pos.currency,
                    "symbol": pos.symbol,
                })

            if cash_balance and cash_balance > 0:
                assets.append({
                    "asset_type": AssetType.CASH,
                    "name": "Trade Republic 现金余额",
                    "value": cash_balance,
                    "currency": "EUR",
                })

        return assets

    async def import_transactions_from_csv(
        self,
        rows: List[dict],
        source: AssetSource = AssetSource.TRADE_REPUBLIC,
        *,
        rebuild_positions_after: bool = False,
    ) -> Tuple[int, int, int, List[str]]:
        """从 CSV 批量导入 Trade Republic 交易记录。"""
        imported = 0
        skipped = 0
        updated = 0
        errors: List[str] = []

        pending: List[tuple[int, Optional[dict]]] = []
        for idx, row in enumerate(rows, start=2):
            try:
                pending.append((idx, self._parse_transaction_row(row)))
            except Exception as exc:
                errors.append(f"第 {idx} 行: {exc}")

        parsed_rows = [p for _idx, p in pending if p is not None]
        self._link_tax_refunds_to_sells(parsed_rows)

        for idx, parsed in pending:
            if parsed is None:
                skipped += 1
                continue
            if parsed.get("transaction_type") == TransactionType.TAX_REFUND:
                sym = (parsed.get("symbol") or "").upper()
                if not _ISIN_RE.fullmatch(sym):
                    skipped += 1
                    continue
            try:
                external_id = parsed.pop("external_id", None)
                existing = await self._find_existing_tr_transaction(source, parsed, external_id)
                if existing:
                    if external_id and not existing.external_id:
                        existing.external_id = external_id
                    if self._backfill_transaction_from_csv(existing, parsed):
                        updated += 1
                    else:
                        skipped += 1
                    continue

                tx = PortfolioTransaction(source=source, external_id=external_id, **parsed)
                self.db.add(tx)
                imported += 1
            except Exception as exc:
                errors.append(f"第 {idx} 行: {exc}")

        if imported > 0 or updated > 0:
            await self.db.flush()
            if rebuild_positions_after and source != AssetSource.TRADE_REPUBLIC:
                await self.rebuild_positions(source)

        if updated:
            logger.info("TR CSV 回填：更新 %d 条已有交易", updated)

        return imported, skipped, updated, errors

    async def upsert_api_positions(
        self,
        positions: List[dict],
        source: AssetSource = AssetSource.TRADE_REPUBLIC,
    ) -> int:
        """用 TR API 快照直接写入持仓（无需 CSV）。"""
        from sqlalchemy import delete

        await self.db.execute(
            delete(PortfolioPosition).where(PortfolioPosition.source == source)
        )
        count = 0
        for item in positions:
            sym = (item.get("symbol") or "").upper()
            if not sym:
                continue
            qty = item.get("quantity") or Decimal("0")
            if qty <= 0:
                continue
            avg = item.get("avg_cost") or Decimal("0")
            mv = item.get("market_value")
            price = (mv / qty).quantize(Decimal("0.0001")) if mv and qty > 0 else None
            self.db.add(
                PortfolioPosition(
                    source=source,
                    symbol=sym,
                    name=item.get("name") or sym,
                    quantity=qty,
                    avg_cost=avg.quantize(Decimal("0.0001")),
                    currency=item.get("currency") or "EUR",
                    current_price=price,
                    market_value=mv,
                )
            )
            count += 1
        await self.db.flush()
        return count

    async def import_pytr_api_rows(
        self,
        rows: List[dict],
        source: AssetSource = AssetSource.TRADE_REPUBLIC,
    ) -> Tuple[int, int, int, List[str]]:
        """导入 pytr timeline API 返回的交易行（不重建持仓，持仓以 API 为准）。"""
        return await self.import_transactions_from_csv(
            rows,
            source=source,
            rebuild_positions_after=False,
        )

    async def replace_tr_transactions_from_api(
        self,
        rows: List[dict],
        source: AssetSource = AssetSource.TRADE_REPUBLIC,
    ) -> Tuple[int, int, int, List[str]]:
        """清空 TR 旧交易记录，全量写入 API timeline 数据。"""
        await self._clear_tr_transactions(source)
        logger.info("已清空 TR 交易记录，准备从 API 全量导入 %d 行", len(rows))
        return await self.import_transactions_from_csv(
            rows,
            source=source,
            rebuild_positions_after=False,
        )

    async def _clear_tr_transactions(self, source: AssetSource = AssetSource.TRADE_REPUBLIC) -> None:
        from sqlalchemy import delete

        await self.db.execute(
            delete(PortfolioTransaction).where(PortfolioTransaction.source == source)
        )
        await self.db.flush()

    @staticmethod
    def _looks_like_official_csv_rows(rows: List[dict]) -> bool:
        if not rows:
            return False
        normalized = {
            PortfolioService._normalize_header(k): (v or "").strip()
            for k, v in rows[0].items()
            if k
        }
        normalized = {
            _CSV_HEADER_ALIASES.get(k, k): v for k, v in normalized.items()
        }
        return PortfolioService._looks_like_tr_official_export(normalized)

    async def replace_tr_transactions_from_official_csv(
        self,
        rows: List[dict],
        source: AssetSource = AssetSource.TRADE_REPUBLIC,
    ) -> Tuple[int, int, int, List[str]]:
        """全量导入 TR App 官方 Transaction export.csv（含 asset_class、TAX_OPTIMIZATION）。"""
        if not self._looks_like_official_csv_rows(rows):
            raise ValueError(
                "不是 TR 官方 Transaction export 格式。"
                "请从 App：个人资料 → Kontoauszüge → Transaktionsexport 下载 CSV。"
            )
        await self._clear_tr_transactions(source)
        logger.info("已清空 TR 交易记录，准备从官方 CSV 全量导入 %d 行", len(rows))
        return await self.import_transactions_from_csv(
            rows,
            source=source,
            rebuild_positions_after=False,
        )

    @staticmethod
    def _backfill_transaction_from_csv(
        existing: PortfolioTransaction,
        parsed: dict,
    ) -> bool:
        """已有交易时回填 taxes 等字段（用于重新导入 pytr CSV）。"""
        changed = False
        taxes = parsed.get("taxes") or Decimal("0")
        if taxes > 0 and existing.taxes != taxes:
            existing.taxes = taxes
            changed = True

        tx_type = parsed.get("transaction_type")
        if tx_type == TransactionType.TAX_REFUND:
            sym = (parsed.get("symbol") or "").upper()
            if sym and _ISIN_RE.fullmatch(sym) and existing.symbol != sym:
                existing.symbol = sym
                changed = True
            name = parsed.get("name")
            if name and existing.name != name:
                existing.name = name
                changed = True
            if existing.transaction_type != TransactionType.TAX_REFUND:
                existing.transaction_type = TransactionType.TAX_REFUND
                existing.quantity = Decimal("0")
                existing.price = Decimal("0")
                changed = True
            if existing.total_amount != parsed["total_amount"]:
                existing.total_amount = parsed["total_amount"]
                changed = True

        fees = parsed.get("fees")
        if fees is not None and fees > 0 and existing.fees != fees:
            existing.fees = fees
            changed = True

        return changed

    async def _find_existing_tr_transaction(
        self,
        source: AssetSource,
        parsed: dict,
        external_id: Optional[str],
    ) -> Optional[PortfolioTransaction]:
        """按 external_id 或 标的+类型+数量+金额 匹配已有 TR 交易。"""
        if external_id:
            stmt = select(PortfolioTransaction).where(
                PortfolioTransaction.source == source,
                PortfolioTransaction.external_id == external_id,
            )
            existing = (await self.db.execute(stmt)).scalar_one_or_none()
            if existing:
                return existing

        stmt = select(PortfolioTransaction).where(
            PortfolioTransaction.source == source,
            PortfolioTransaction.symbol == parsed["symbol"],
            PortfolioTransaction.transaction_type == parsed["transaction_type"],
        )
        candidates = (await self.db.execute(stmt)).scalars().all()
        target_qty = parsed["quantity"].quantize(Decimal("0.000001"))
        target_total = parsed["total_amount"].quantize(Decimal("0.01"))

        for candidate in candidates:
            if candidate.quantity.quantize(Decimal("0.000001")) != target_qty:
                continue
            if abs(candidate.total_amount - target_total) > Decimal("1.00"):
                continue
            return candidate
        return None

    def _parse_transaction_row(self, row: dict) -> Optional[dict]:
        """解析单行 CSV，支持 Trade Republic / pytr 导出格式与简易格式。"""
        normalized = {self._normalize_header(k): (v or "").strip() for k, v in row.items() if k}
        normalized = {
            _CSV_HEADER_ALIASES.get(k, k): v for k, v in normalized.items()
        }

        if self._looks_like_tr_official_export(normalized):
            return self._parse_tr_official_export_row(normalized)

        if self._looks_like_tr_export(normalized):
            return self._parse_tr_export_row(normalized)

        if self._looks_like_pytr_export(normalized):
            return self._parse_pytr_export_row(normalized)

        return self._parse_simple_row(normalized)

    @staticmethod
    def _extract_isin_from_text(*parts: Optional[str]) -> Optional[str]:
        for part in parts:
            if not part:
                continue
            match = _ISIN_RE.search(str(part).upper())
            if match:
                return match.group(0)
        return None

    @staticmethod
    def _resolve_symbol_from_pytr_row(row: dict) -> Optional[str]:
        """pytr 导出：衍生品买卖常在 note 中带 ISIN，isin 列可能为空。"""
        for key in ("isin", "isin2"):
            raw = (row.get(key) or "").upper().strip()
            if _ISIN_RE.fullmatch(raw):
                return raw
        note = row.get("note") or row.get("name") or ""
        return PortfolioService._extract_isin_from_text(note)

    @staticmethod
    def _resolve_tax_refund_symbol(
        symbol: str,
        *,
        name: str = "",
        note: str = "",
        description: str = "",
    ) -> tuple[str, str]:
        """解析 Steuerkorrektur / TAX_OPTIMIZATION 对应 ISIN。"""
        sym = (symbol or "").upper().strip()
        if _ISIN_RE.fullmatch(sym):
            return sym, name or sym
        extracted = PortfolioService._extract_isin_from_text(
            sym, name, note, description
        )
        if extracted:
            display = (name or note or description or extracted).strip()
            if " - " in display:
                display = display.split(" - ", 1)[0].strip()
            return extracted, display or extracted
        return sym or "TAXOPT", name or note or description or "Steuerkorrektur"

    @staticmethod
    def _as_utc(dt: datetime) -> datetime:
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    @staticmethod
    def _link_tax_refunds_to_sells(parsed_rows: List[dict]) -> None:
        """官方 CSV 的 TAX_OPTIMIZATION 常无 ISIN，按时间/预扣税金额关联到近期卖出。"""
        sells = [
            p
            for p in parsed_rows
            if p.get("transaction_type") == TransactionType.SELL
            and _ISIN_RE.fullmatch((p.get("symbol") or "").upper())
        ]
        refunds = [
            p
            for p in parsed_rows
            if p.get("transaction_type") == TransactionType.TAX_REFUND
            and not _ISIN_RE.fullmatch((p.get("symbol") or "").upper())
        ]
        if not sells or not refunds:
            return

        used_sell_ids: set[int] = set()

        for refund in sorted(refunds, key=lambda r: r["executed_at"]):
            amount = refund["total_amount"]
            refund_at = PortfolioService._as_utc(refund["executed_at"])
            candidates: List[tuple[dict, timedelta, Decimal]] = []
            for sell in sells:
                if id(sell) in used_sell_ids:
                    continue
                sell_at = PortfolioService._as_utc(sell["executed_at"])
                delta = refund_at - sell_at
                if timedelta(0) < delta <= timedelta(days=7):
                    tax = sell.get("taxes") or Decimal("0")
                    candidates.append((sell, delta, tax))

            matched: Optional[dict] = None

            for sell, _delta, tax in candidates:
                if tax > 0 and abs(tax - amount) <= Decimal("0.05"):
                    matched = sell
                    break

            if not matched:
                taxed = [(s, d, t) for s, d, t in candidates if t > 0]
                if taxed:
                    best_sell, _best_d, best_tax = min(
                        taxed, key=lambda item: abs(item[2] - amount)
                    )
                    tolerance = max(Decimal("1"), amount * Decimal("0.15"))
                    if abs(best_tax - amount) <= tolerance:
                        matched = best_sell

            if not matched:
                window = [
                    (s, d)
                    for s, d, _t in candidates
                    if timedelta(hours=8) <= d <= timedelta(hours=48)
                ]
                if len(window) == 1:
                    matched = window[0][0]

            if not matched:
                recent_taxed = [
                    (s, d, t)
                    for s, d, t in candidates
                    if d <= timedelta(hours=48) and t > 0
                ]
                if len(recent_taxed) == 1:
                    matched = recent_taxed[0][0]

            if not matched and amount >= Decimal("50"):
                taxed = sorted(
                    [(s, d, t) for s, d, t in candidates if t > 0],
                    key=lambda item: item[2],
                    reverse=True,
                )
                if taxed:
                    top_sell, _top_d, top_tax = taxed[0]
                    if amount <= top_tax and amount >= top_tax * Decimal("0.2"):
                        matched = top_sell

            if not matched and amount >= Decimal("20"):
                recent = sorted(
                    [(s, d) for s, d, _t in candidates if d <= timedelta(hours=36)],
                    key=lambda item: item[1],
                )
                if recent:
                    matched = recent[0][0]

            if not matched:
                continue

            refund["symbol"] = matched["symbol"]
            refund["name"] = matched["name"]
            meta = dict(refund.get("metadata_json") or {})
            meta["tax_refund"] = True
            meta["linked_from_sell"] = True
            refund["metadata_json"] = meta
            used_sell_ids.add(id(matched))

    @staticmethod
    def _looks_like_pytr_export(row: dict) -> bool:
        return "isin" in row and "type" in row and ("date" in row or "shares" in row)

    @staticmethod
    def _looks_like_tr_official_export(row: dict) -> bool:
        return "transactionid" in row or "transaction_id" in row

    def _parse_tr_official_export_row(self, row: dict) -> Optional[dict]:
        """Trade Republic App 官方 Transaction export.csv。"""
        category = (row.get("category") or "").upper()
        type_raw = (row.get("type") or "").upper()

        if category == "TRADING":
            if type_raw == "BUY":
                tx_type = TransactionType.BUY
            elif type_raw == "SELL":
                tx_type = TransactionType.SELL
            else:
                return None
        elif category == "CASH" and type_raw == "DIVIDEND":
            tx_type = TransactionType.DIVIDEND
        elif category == "CASH" and type_raw == "TAX_OPTIMIZATION":
            tx_type = TransactionType.TAX_REFUND
        elif category == "CASH" and type_raw in {"TRANSFER_INBOUND", "TRANSFER_OUTBOUND", "TRANSFER_INSTANT_OUTBOUND"}:
            tx_type = TransactionType.DEPOSIT if "INBOUND" in type_raw else TransactionType.WITHDRAWAL
        elif category == "CASH" and type_raw == "INTEREST_PAYMENT":
            tx_type = TransactionType.INTEREST
        else:
            return None

        metadata: dict = {"tr_category": category, "tr_type": type_raw}
        asset_class = (row.get("assetclass") or row.get("asset_class") or "").upper()
        if asset_class:
            metadata["asset_class"] = asset_class
        if row.get("description"):
            metadata["description"] = row.get("description")
        orig_amt = row.get("originalamount") or row.get("original_amount")
        orig_cur = row.get("originalcurrency") or row.get("original_currency")
        fx_rate = row.get("fxrate") or row.get("fx_rate")
        if orig_amt:
            metadata["original_amount"] = orig_amt
        if orig_cur:
            metadata["original_currency"] = orig_cur
        if fx_rate:
            metadata["fx_rate"] = fx_rate

        if tx_type in {TransactionType.DEPOSIT, TransactionType.WITHDRAWAL, TransactionType.INTEREST}:
            amount = abs(self._parse_decimal(row.get("amount") or "0"))
            if amount <= 0:
                return None
            executed_at = self._parse_datetime(row.get("datetime") or row.get("date"))
            external_id = row.get("transactionid") or row.get("transaction_id")
            tax_raw = self._parse_decimal(row.get("tax") or "0")
            taxes = abs(tax_raw) if tax_raw < 0 else Decimal("0")
            name = row.get("description") or row.get("name") or type_raw.replace("_", " ").title()
            return {
                "symbol": "CASH_EUR",
                "name": name,
                "transaction_type": tx_type,
                "quantity": Decimal("1"),
                "price": amount,
                "total_amount": amount,
                "currency": (row.get("currency") or "EUR").upper()[:3],
                "fees": Decimal("0"),
                "taxes": taxes,
                "external_id": external_id,
                "executed_at": executed_at,
                "metadata_json": metadata or None,
            }

        symbol = (row.get("symbol") or "").upper()
        if tx_type == TransactionType.TAX_REFUND:
            refund = abs(self._parse_decimal(row.get("tax") or row.get("amount") or "0"))
            if refund <= 0:
                return None
            executed_at = self._parse_datetime(row.get("datetime") or row.get("date"))
            external_id = row.get("transactionid") or row.get("transaction_id")
            description = row.get("description") or row.get("name") or ""
            sym, display_name = self._resolve_tax_refund_symbol(
                symbol,
                name=description,
                note=description,
                description=description,
            )
            metadata["freistellungsauftrag"] = type_raw == "TAX_OPTIMIZATION"
            metadata["tax_refund"] = True
            parsed_symbol = sym if _ISIN_RE.fullmatch(sym) else ""
            parsed_name = display_name if parsed_symbol else (description or "Steuerkorrektur")
            return {
                "symbol": parsed_symbol,
                "name": parsed_name,
                "transaction_type": tx_type,
                "quantity": Decimal("0"),
                "price": Decimal("0"),
                "total_amount": refund,
                "currency": (row.get("currency") or "EUR").upper()[:3],
                "fees": Decimal("0"),
                "taxes": Decimal("0"),
                "external_id": external_id,
                "executed_at": executed_at,
                "metadata_json": metadata,
            }

        if not symbol:
            return None

        quantity = abs(self._parse_decimal(row.get("shares") or "0"))
        if quantity <= 0 and tx_type != TransactionType.DIVIDEND:
            return None

        price = abs(self._parse_decimal(row.get("price") or "0"))
        amount = abs(self._parse_decimal(row.get("amount") or "0"))
        if amount <= 0 and price > 0 and quantity > 0:
            amount = (price * quantity).quantize(Decimal("0.01"))
        if amount <= 0:
            return None

        if tx_type == TransactionType.DIVIDEND and quantity <= 0:
            quantity = Decimal("1")
            price = amount

        fees = abs(self._parse_decimal(row.get("fee") or "0"))
        tax_raw = self._parse_decimal(row.get("tax") or "0")
        taxes = abs(tax_raw) if tax_raw < 0 else Decimal("0")

        executed_at = self._parse_datetime(row.get("datetime") or row.get("date"))
        external_id = row.get("transactionid") or row.get("transaction_id")
        name = row.get("name") or symbol

        return {
            "symbol": symbol,
            "name": name,
            "transaction_type": tx_type,
            "quantity": quantity,
            "price": price if price > 0 else (amount / quantity).quantize(Decimal("0.0001")),
            "total_amount": amount,
            "currency": (row.get("currency") or "EUR").upper()[:3],
            "fees": fees,
            "taxes": taxes,
            "external_id": external_id,
            "executed_at": executed_at,
            "metadata_json": metadata or None,
        }

    def _parse_pytr_export_row(self, row: dict) -> Optional[dict]:
        """pytr transactions 导出：date, type, value, note, isin, shares, fees, taxes。"""
        tx_type = self._parse_pytr_type(row.get("type", ""))
        if tx_type is None:
            return None

        executed_at = self._parse_datetime(row.get("date") or row.get("timestamp") or row.get("zeitpunkt"))
        external_id = row.get("id") or None
        note = row.get("note") or row.get("name") or ""

        if tx_type == TransactionType.TAX_REFUND:
            total = abs(self._parse_decimal(row.get("value") or row.get("amount") or "0"))
            if total <= 0:
                return None
            sym, display_name = self._resolve_tax_refund_symbol(
                (row.get("isin") or "").upper(),
                name=note,
                note=note,
            )
            parsed_symbol = sym if _ISIN_RE.fullmatch(sym) else ""
            parsed_name = display_name if parsed_symbol else (note or "Steuerkorrektur")
            if not external_id:
                external_id = f"{parsed_symbol or 'TAXOPT'}:{executed_at.isoformat()}:tax_refund:{total}"
            return {
                "symbol": parsed_symbol,
                "name": parsed_name,
                "transaction_type": tx_type,
                "quantity": Decimal("0"),
                "price": Decimal("0"),
                "total_amount": total,
                "currency": (row.get("currency") or "EUR").upper()[:3],
                "fees": Decimal("0"),
                "taxes": Decimal("0"),
                "external_id": external_id,
                "executed_at": executed_at,
            }

        symbol = PortfolioService._resolve_symbol_from_pytr_row(row)
        if not symbol:
            return None

        name = note or symbol
        if " - " in name:
            name = name.split(" - ", 1)[0].strip() or name

        quantity = abs(self._parse_decimal(row.get("shares") or "0"))
        if quantity <= 0:
            return None

        total = abs(self._parse_decimal(row.get("value") or "0"))
        if total <= 0:
            return None

        price = (total / quantity).quantize(Decimal("0.0001"))
        fees = abs(self._parse_decimal(row.get("fees") or row.get("commission") or "0"))
        taxes = abs(self._parse_decimal(row.get("taxes") or "0"))

        if not external_id:
            external_id = f"{symbol}:{executed_at.isoformat()}:{tx_type.value}:{quantity}"

        return {
            "symbol": symbol,
            "name": name,
            "transaction_type": tx_type,
            "quantity": quantity,
            "price": price,
            "total_amount": total,
            "currency": (row.get("currency") or "EUR").upper()[:3],
            "fees": fees,
            "taxes": taxes,
            "external_id": external_id,
            "executed_at": executed_at,
        }

    @staticmethod
    def _parse_pytr_type(raw: str) -> Optional[TransactionType]:
        value = raw.strip().lower()
        buy_tokens = ("buy", "purchase", "kauf", "买入", "bought")
        sell_tokens = ("sell", "sale", "verkauf", "卖出", "sold")
        dividend_tokens = ("dividend", "dividende", "ausschüttung", "ausschuettung", "分红")
        tax_refund_tokens = (
            "tax_refund",
            "tax refund",
            "tax correction",
            "tax_correction",
            "steuerkorrektur",
            "steuerkorrekturen",
            "tax optimization",
            "tax_optimization",
        )
        if any(token in value for token in buy_tokens):
            return TransactionType.BUY
        if any(token in value for token in sell_tokens):
            return TransactionType.SELL
        if any(token in value for token in dividend_tokens):
            return TransactionType.DIVIDEND
        if any(token in value for token in tax_refund_tokens):
            return TransactionType.TAX_REFUND
        return None

    @staticmethod
    def _parse_trade_type(raw: str) -> Optional[TransactionType]:
        return PortfolioService._parse_pytr_type(raw)

    @staticmethod
    def _normalize_header(header: str) -> str:
        return re.sub(r"[\s_-]+", "", header.strip().lower())

    @staticmethod
    def _looks_like_tr_export(row: dict) -> bool:
        return "type" in row and "instrument" in row

    def _parse_tr_export_row(self, row: dict) -> Optional[dict]:
        tx_type = self._parse_trade_type(row.get("type", ""))
        if tx_type is None:
            return None

        quantity = self._parse_decimal(row.get("shares", "0"))
        if quantity == 0:
            return None

        quantity = abs(quantity)

        symbol = row.get("instrument") or row.get("symbol") or row.get("name") or "UNKNOWN"
        name = row.get("name") or symbol
        price = self._parse_decimal(row.get("rate") or row.get("price") or "0")
        if price <= 0:
            raise ValueError("缺少有效单价 (Rate/price)")

        executed_at = self._parse_datetime(row.get("timestamp") or row.get("executedat") or row.get("date"))
        fees = self._parse_decimal(row.get("commission") or row.get("fees") or "0")
        taxes = abs(self._parse_decimal(row.get("taxes") or row.get("steuern") or "0"))

        return {
            "symbol": symbol.upper(),
            "name": name,
            "transaction_type": tx_type,
            "quantity": quantity,
            "price": price,
            "total_amount": quantity * price,
            "currency": (row.get("currency") or "EUR").upper()[:3],
            "fees": abs(fees),
            "taxes": taxes,
            "external_id": row.get("id") or None,
            "executed_at": executed_at,
        }

    def _parse_simple_row(self, row: dict) -> Optional[dict]:
        symbol = row.get("symbol") or row.get("instrument")
        name = row.get("name") or symbol
        tx_type_raw = (row.get("transactiontype") or row.get("type") or "").lower()
        quantity_raw = row.get("quantity") or row.get("shares")
        price_raw = row.get("price") or row.get("rate")
        executed_raw = row.get("executedat") or row.get("timestamp") or row.get("date")

        if not all([symbol, name, tx_type_raw, quantity_raw, price_raw, executed_raw]):
            return None

        tx_type_map = {
            "buy": TransactionType.BUY,
            "purchase": TransactionType.BUY,
            "sell": TransactionType.SELL,
            "sale": TransactionType.SELL,
        }
        tx_type = tx_type_map.get(tx_type_raw)
        if tx_type is None:
            raise ValueError(f"不支持的交易类型: {tx_type_raw}")

        quantity = abs(self._parse_decimal(quantity_raw))
        price = self._parse_decimal(price_raw)
        if quantity <= 0 or price <= 0:
            raise ValueError("数量与单价必须大于 0")

        executed_at = self._parse_datetime(executed_raw)
        fees = self._parse_decimal(row.get("fees") or row.get("commission") or "0")
        taxes = abs(self._parse_decimal(row.get("taxes") or row.get("steuern") or "0"))

        return {
            "symbol": symbol.upper(),
            "name": name,
            "transaction_type": tx_type,
            "quantity": quantity,
            "price": price,
            "total_amount": quantity * price,
            "currency": (row.get("currency") or "EUR").upper()[:3],
            "fees": abs(fees),
            "taxes": taxes,
            "external_id": row.get("externalid") or row.get("id") or None,
            "executed_at": executed_at,
        }

    @staticmethod
    def _parse_decimal(value: str) -> Decimal:
        cleaned = value.strip().replace(" ", "").replace("€", "")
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
        if value.endswith("Z"):
            try:
                return datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                pass
        formats = [
            "%Y-%m-%dT%H:%M:%S.%f%z",
            "%Y-%m-%dT%H:%M:%S%z",
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%dT%H:%M:%S.%f",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d",
            "%d.%m.%Y %H:%M:%S",
            "%d.%m.%Y %H:%M",
            "%d.%m.%Y",
            "%d %b %y %H:%M %z",
            "%d %b %Y %H:%M %z",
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
