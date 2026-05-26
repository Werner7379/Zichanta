"""净资产引擎 — 汇总所有资产、生成历史快照。"""

import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AssetSource, BalanceHistoryPoint, NetWorthSnapshot, NormalizedAsset, PortfolioTransaction, SourceSyncStatus, TransactionType
from app.schemas import (
    NetWorthHistoryPoint,
    NetWorthSummary,
    NormalizedAssetOut,
    SourceBreakdown,
    SourceSyncStatusOut,
)
from app.services.asset_service import AssetService, SOURCE_LABELS
from app.services.fx_service import FxService

logger = logging.getLogger(__name__)

# 需要在同步状态面板展示的来源
DISPLAY_SOURCES = [
    AssetSource.DEUTSCHE_BANK,
    AssetSource.TRADE_REPUBLIC,
    AssetSource.CUSTOM,
]

# 不参与净资产汇总的来源（PayPal 交易仍可在分析页查看/导出）
EXCLUDED_FROM_NET_WORTH = frozenset({AssetSource.PAYPAL})


class NetWorthService:
    """净资产计算与历史快照服务。"""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.fx = FxService(db)
        self.asset_service = AssetService(db)

    @staticmethod
    def _source_group_key(asset: NormalizedAsset) -> Tuple[str, Optional[int]]:
        if asset.source == AssetSource.CUSTOM:
            return (AssetSource.CUSTOM.value, asset.category_id)
        return (asset.source.value, None)

    def _group_assets(self, all_assets: List[NormalizedAsset]) -> Dict[Tuple[str, Optional[int]], List[NormalizedAsset]]:
        """按来源分组。自动同步来源每次 replace 后仅保留一批记录，不再按名称去重。"""
        groups: Dict[Tuple[str, Optional[int]], List[NormalizedAsset]] = {}

        for asset in all_assets:
            key = self._source_group_key(asset)
            groups.setdefault(key, []).append(asset)

        return groups

    async def _build_portfolio_history(
        self,
        source: AssetSource = AssetSource.TRADE_REPUBLIC,
    ) -> List[NetWorthHistoryPoint]:
        """根据 CSV 导入的交易记录，按日回放持仓成本（用于历史趋势图）。"""
        stmt = (
            select(PortfolioTransaction)
            .where(PortfolioTransaction.source == source)
            .order_by(PortfolioTransaction.executed_at.asc())
        )
        result = await self.db.execute(stmt)
        transactions = result.scalars().all()
        if not transactions:
            return []

        rates = await self.fx.get_rates()
        ledger: Dict[str, dict] = {}
        daily: Dict[str, NetWorthHistoryPoint] = {}

        for tx in transactions:
            sym = tx.symbol
            if sym not in ledger:
                ledger[sym] = {
                    "quantity": Decimal("0"),
                    "total_cost": Decimal("0"),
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
                        ledger[sym] = {"quantity": Decimal("0"), "total_cost": Decimal("0")}

            total_eur = sum(
                (data["total_cost"] for data in ledger.values() if data["quantity"] > 0),
                Decimal("0"),
            ).quantize(Decimal("0.01"))

            if total_eur <= 0:
                continue

            day_key = tx.executed_at.date().isoformat()
            total_cny = self.fx.from_eur(total_eur, "CNY", rates).quantize(Decimal("0.01"))
            daily[day_key] = NetWorthHistoryPoint(
                snapshot_at=tx.executed_at,
                total_eur=total_eur,
                total_cny=total_cny,
                breakdown={source.value: total_eur},
            )

        return [daily[k] for k in sorted(daily.keys())]

    async def _build_balance_history(
        self,
        source: AssetSource = AssetSource.DEUTSCHE_BANK,
    ) -> List[NetWorthHistoryPoint]:
        """根据 CSV 导入的余额历史点，按日汇总各账户余额。"""
        stmt = (
            select(BalanceHistoryPoint)
            .where(BalanceHistoryPoint.source == source)
            .order_by(BalanceHistoryPoint.snapshot_at.asc())
        )
        result = await self.db.execute(stmt)
        points = result.scalars().all()
        if not points:
            return []

        rates = await self.fx.get_rates()
        daily_accounts: Dict[str, Dict[str, Decimal]] = {}

        for point in points:
            day_key = point.snapshot_at.date().isoformat()
            daily_accounts.setdefault(day_key, {})[point.account_name] = point.balance_eur

        output: List[NetWorthHistoryPoint] = []
        for day_key in sorted(daily_accounts.keys()):
            total_eur = sum(daily_accounts[day_key].values()).quantize(Decimal("0.01"))
            if total_eur <= 0:
                continue
            snapshot_at = datetime.fromisoformat(day_key).replace(tzinfo=timezone.utc)
            total_cny = self.fx.from_eur(total_eur, "CNY", rates).quantize(Decimal("0.01"))
            output.append(
                NetWorthHistoryPoint(
                    snapshot_at=snapshot_at,
                    total_eur=total_eur,
                    total_cny=total_cny,
                    breakdown={source.value: total_eur},
                )
            )
        return output

    @staticmethod
    def _tx_cash_delta(tx: PortfolioTransaction) -> Decimal:
        """现金类交易对余额的增减（用于 CSV 交易回放）。"""
        if tx.transaction_type in (TransactionType.DEPOSIT, TransactionType.DIVIDEND):
            return tx.total_amount
        if tx.transaction_type in (TransactionType.WITHDRAWAL, TransactionType.FEE):
            return -tx.total_amount
        if tx.transaction_type == TransactionType.TRANSFER:
            return tx.total_amount
        return Decimal("0")

    def _tx_cash_delta_eur(self, tx: PortfolioTransaction, rates: dict) -> Decimal:
        """现金交易增减，统一换算为 EUR。"""
        delta = self._tx_cash_delta(tx)
        if delta == 0:
            return Decimal("0")
        eur_amount = self.fx.to_eur(abs(delta), tx.currency, rates)
        return eur_amount if delta > 0 else -eur_amount

    async def _infer_cash_opening(
        self,
        source: AssetSource,
        transactions: List[PortfolioTransaction],
    ) -> Decimal:
        """根据当前账户余额反推期初余额，使回放末值与录入余额一致。"""
        if not transactions:
            return Decimal("0")

        rates = await self.fx.get_rates()
        net_change = sum(self._tx_cash_delta_eur(tx, rates) for tx in transactions)

        if source == AssetSource.DEUTSCHE_BANK:
            from app.integrations.deutsche_bank_manual import DEUTSCHE_BANK_CATEGORY_NAME
            from app.models import AssetCategory, ManualAssetEntry

            stmt = (
                select(ManualAssetEntry)
                .join(AssetCategory)
                .where(AssetCategory.name == DEUTSCHE_BANK_CATEGORY_NAME)
                .order_by(ManualAssetEntry.recorded_at.desc())
            )
            result = await self.db.execute(stmt)
            entries = result.scalars().all()
            seen: set[str] = set()
            closing = Decimal("0")
            for entry in entries:
                if entry.name in seen:
                    continue
                seen.add(entry.name)
                closing += self.fx.to_eur(entry.value, entry.currency, rates)
            if closing > 0:
                return (closing - net_change).quantize(Decimal("0.01"))

        if source == AssetSource.PAYPAL:
            stmt = (
                select(NormalizedAsset)
                .where(NormalizedAsset.source == AssetSource.PAYPAL)
                .order_by(NormalizedAsset.recorded_at.desc())
            )
            result = await self.db.execute(stmt)
            assets = result.scalars().all()
            closing = sum(a.value_eur for a in assets)
            return (closing - net_change).quantize(Decimal("0.01"))

        stmt = (
            select(BalanceHistoryPoint)
            .where(BalanceHistoryPoint.source == source)
            .order_by(BalanceHistoryPoint.snapshot_at.desc())
            .limit(1)
        )
        result = await self.db.execute(stmt)
        latest_point = result.scalar_one_or_none()
        if latest_point:
            return (latest_point.balance_eur - net_change).quantize(Decimal("0.01"))

        return Decimal("0")

    async def _build_cash_history_from_transactions(
        self,
        source: AssetSource,
    ) -> List[NetWorthHistoryPoint]:
        """根据 CSV 导入的存取款/转账交易，按日回放现金余额（德银等）。"""
        stmt = (
            select(PortfolioTransaction)
            .where(PortfolioTransaction.source == source)
            .order_by(PortfolioTransaction.executed_at.asc())
        )
        result = await self.db.execute(stmt)
        transactions = result.scalars().all()
        if not transactions:
            return []

        rates = await self.fx.get_rates()
        opening = await self._infer_cash_opening(source, transactions)
        balance = opening
        daily: Dict[str, NetWorthHistoryPoint] = {}

        for tx in transactions:
            delta = self._tx_cash_delta_eur(tx, rates)
            if delta == 0:
                continue
            balance = (balance + delta).quantize(Decimal("0.01"))
            day_key = tx.executed_at.date().isoformat()
            total_cny = self.fx.from_eur(balance, "CNY", rates).quantize(Decimal("0.01"))
            daily[day_key] = NetWorthHistoryPoint(
                snapshot_at=tx.executed_at,
                total_eur=balance,
                total_cny=total_cny,
                breakdown={source.value: balance},
            )

        return [daily[k] for k in sorted(daily.keys())]

    def _merge_daily_prefer_primary(
        self,
        primary: List[NetWorthHistoryPoint],
        fallback: List[NetWorthHistoryPoint],
    ) -> List[NetWorthHistoryPoint]:
        """合并历史：primary（如 Saldo 快照）优先，缺失日期用 fallback（交易回放）补全。"""
        merged: Dict[str, NetWorthHistoryPoint] = {
            self._day_key(p.snapshot_at): p for p in fallback
        }
        for point in primary:
            merged[self._day_key(point.snapshot_at)] = point
        return sorted(merged.values(), key=lambda p: p.snapshot_at)

    def _merge_partial_histories(
        self,
        partial_lists: List[List[NetWorthHistoryPoint]],
    ) -> List[NetWorthHistoryPoint]:
        """合并多个来源的部分历史（按日累加 total 与 breakdown）。"""
        combined: Dict[str, NetWorthHistoryPoint] = {}
        for points in partial_lists:
            for point in points:
                key = self._day_key(point.snapshot_at)
                if key not in combined:
                    combined[key] = NetWorthHistoryPoint(
                        snapshot_at=point.snapshot_at,
                        total_eur=point.total_eur,
                        total_cny=point.total_cny,
                        breakdown=dict(point.breakdown),
                    )
                    continue
                existing = combined[key]
                total_eur = (existing.total_eur + point.total_eur).quantize(Decimal("0.01"))
                total_cny = (existing.total_cny + point.total_cny).quantize(Decimal("0.01"))
                breakdown = dict(existing.breakdown)
                for src, val in point.breakdown.items():
                    breakdown[src] = breakdown.get(src, Decimal("0")) + val
                combined[key] = NetWorthHistoryPoint(
                    snapshot_at=max(existing.snapshot_at, point.snapshot_at),
                    total_eur=total_eur,
                    total_cny=total_cny,
                    breakdown=breakdown,
                )
        return sorted(combined.values(), key=lambda p: p.snapshot_at)

    @staticmethod
    def _day_key(dt: datetime) -> str:
        return dt.date().isoformat()

    def _merge_history_points(
        self,
        portfolio_points: List[NetWorthHistoryPoint],
        sync_points: List[NetWorthHistoryPoint],
    ) -> List[NetWorthHistoryPoint]:
        """合并 CSV 回放历史与同步快照；同一天优先使用同步快照（含实时市值）。"""
        merged: Dict[str, NetWorthHistoryPoint] = {}
        for point in portfolio_points:
            merged[self._day_key(point.snapshot_at)] = point
        for point in sync_points:
            merged[self._day_key(point.snapshot_at)] = point
        return sorted(merged.values(), key=lambda p: p.snapshot_at)

    async def compute_current(self) -> NetWorthSummary:
        """计算当前净资产汇总（不含 EXCLUDED_FROM_NET_WORTH 中的来源）。"""
        stmt = select(NormalizedAsset).order_by(NormalizedAsset.recorded_at.desc())
        result = await self.db.execute(stmt)
        all_assets = [
            a for a in result.scalars().all()
            if a.source not in EXCLUDED_FROM_NET_WORTH
        ]

        grouped = self._group_assets(all_assets)

        breakdown: List[SourceBreakdown] = []
        assets_out: List[NormalizedAssetOut] = []
        total_eur = Decimal("0")
        total_cny = Decimal("0")

        for (source_key, category_id), source_assets in grouped.items():
            source_eur = sum(a.value_eur for a in source_assets)
            source_cny = sum(a.value_cny for a in source_assets)
            last_updated = max(a.recorded_at for a in source_assets)

            if category_id is not None:
                label = source_assets[0].category_name or f"类目 #{category_id}"
            else:
                try:
                    label = SOURCE_LABELS.get(AssetSource(source_key), source_key)
                except ValueError:
                    label = source_key

            breakdown.append(
                SourceBreakdown(
                    source=source_key,
                    source_label=label,
                    category_id=category_id,
                    total_eur=source_eur,
                    total_cny=source_cny,
                    asset_count=len(source_assets),
                    last_updated=last_updated,
                )
            )
            total_eur += source_eur
            total_cny += source_cny
            assets_out.extend(NormalizedAssetOut.model_validate(a) for a in source_assets)

        return NetWorthSummary(
            total_eur=total_eur.quantize(Decimal("0.01")),
            total_cny=total_cny.quantize(Decimal("0.01")),
            breakdown=sorted(breakdown, key=lambda b: b.total_eur, reverse=True),
            assets=assets_out,
            snapshot_at=datetime.now(timezone.utc),
        )

    async def create_snapshot(self) -> NetWorthSnapshot:
        """创建并持久化净资产历史快照。"""
        summary = await self.compute_current()
        rates = await self.fx.get_rates()

        breakdown_dict: dict[str, float] = {}
        for b in summary.breakdown:
            key = f"category:{b.category_id}" if b.category_id else b.source
            breakdown_dict[key] = float(b.total_eur)

        snapshot = NetWorthSnapshot(
            total_eur=summary.total_eur,
            total_cny=summary.total_cny,
            breakdown_json=breakdown_dict,
            fx_rates_json={k: float(v) for k, v in rates.items()},
            snapshot_at=datetime.now(timezone.utc),
        )
        self.db.add(snapshot)
        await self.db.flush()
        return snapshot

    async def get_history(
        self,
        limit: int | None = 0,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> List[NetWorthHistoryPoint]:
        """获取净资产历史趋势数据（含 CSV/PDF 交易回放 + 同步快照）。

        limit <= 0 或 None 时返回全部历史，不做截断。
        start_date / end_date 可选，按 snapshot_at 过滤。
        """
        stmt = (
            select(NetWorthSnapshot)
            .order_by(NetWorthSnapshot.snapshot_at.asc())
        )
        result = await self.db.execute(stmt)
        snapshots = result.scalars().all()

        sync_points = [
            NetWorthHistoryPoint(
                snapshot_at=s.snapshot_at,
                total_eur=s.total_eur,
                total_cny=s.total_cny,
                breakdown={k: Decimal(str(v)) for k, v in s.breakdown_json.items()},
            )
            for s in snapshots
        ]

        portfolio_points = await self._build_portfolio_history(AssetSource.TRADE_REPUBLIC)
        db_balance_points = await self._build_balance_history(AssetSource.DEUTSCHE_BANK)
        db_cash_points = await self._build_cash_history_from_transactions(AssetSource.DEUTSCHE_BANK)
        db_points = self._merge_daily_prefer_primary(db_balance_points, db_cash_points)
        partial_merged = self._merge_partial_histories([portfolio_points, db_points])

        if partial_merged or sync_points:
            merged = self._merge_history_points(partial_merged, sync_points)
        else:
            merged = sync_points

        if start_date or end_date:
            filtered: List[NetWorthHistoryPoint] = []
            for point in merged:
                if start_date and point.snapshot_at < start_date:
                    continue
                if end_date and point.snapshot_at > end_date:
                    continue
                filtered.append(point)
            merged = filtered

        if limit is None or limit <= 0:
            return self._exclude_paypal_from_history(merged)
        return self._exclude_paypal_from_history(merged[-limit:])

    @staticmethod
    def _exclude_paypal_from_history(
        points: List[NetWorthHistoryPoint],
    ) -> List[NetWorthHistoryPoint]:
        """图表用历史：剔除 PayPal（交易仍可在分析页查看）。"""
        output: List[NetWorthHistoryPoint] = []
        for point in points:
            paypal_eur = point.breakdown.get("paypal", Decimal("0"))
            if paypal_eur <= 0:
                output.append(point)
                continue
            new_eur = (point.total_eur - paypal_eur).quantize(Decimal("0.01"))
            ratio = (new_eur / point.total_eur) if point.total_eur > 0 else Decimal("0")
            new_cny = (point.total_cny * ratio).quantize(Decimal("0.01"))
            new_breakdown = {k: v for k, v in point.breakdown.items() if k != "paypal"}
            output.append(
                NetWorthHistoryPoint(
                    snapshot_at=point.snapshot_at,
                    total_eur=new_eur,
                    total_cny=new_cny,
                    breakdown=new_breakdown,
                )
            )
        return output

    async def get_sync_status(self) -> List[SourceSyncStatusOut]:
        """获取各数据源同步状态。"""
        stmt = select(SourceSyncStatus)
        result = await self.db.execute(stmt)
        statuses = {s.source: s for s in result.scalars().all()}

        output: List[SourceSyncStatusOut] = []
        for source in DISPLAY_SOURCES:
            status = statuses.get(source)
            if status:
                output.append(
                    SourceSyncStatusOut(
                        source=source,
                        source_label=SOURCE_LABELS.get(source, source.value),
                        last_sync_at=status.last_sync_at,
                        last_success_at=status.last_success_at,
                        status=status.status,
                        error_message=status.error_message,
                    )
                )
            else:
                output.append(
                    SourceSyncStatusOut(
                        source=source,
                        source_label=SOURCE_LABELS.get(source, source.value),
                        status="未同步",
                    )
                )
        return output

    async def update_sync_status(
        self,
        source: AssetSource,
        success: bool,
        error_message: Optional[str] = None,
    ) -> None:
        """更新数据源同步状态。"""
        stmt = select(SourceSyncStatus).where(SourceSyncStatus.source == source)
        result = await self.db.execute(stmt)
        status = result.scalar_one_or_none()

        now = datetime.now(timezone.utc)
        if status is None:
            status = SourceSyncStatus(source=source)
            self.db.add(status)

        status.last_sync_at = now
        status.status = "成功" if success else "失败"
        if success:
            status.last_success_at = now
            status.error_message = None
        else:
            status.error_message = error_message

        await self.db.flush()
