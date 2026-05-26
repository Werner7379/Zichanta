"""数据库模型定义。"""

import enum
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    JSON,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class AssetSource(str, enum.Enum):
    """资产来源枚举（自动同步来源 + 自定义类目）。"""
    DEUTSCHE_BANK = "deutsche_bank"
    PAYPAL = "paypal"
    TRADE_REPUBLIC = "trade_republic"
    CUSTOM = "custom"


class AssetType(str, enum.Enum):
    """资产类型枚举。"""
    CASH = "cash"
    STOCK = "stock"
    ETF = "etf"
    BOND = "bond"
    CRYPTO = "crypto"
    REAL_ESTATE = "real_estate"
    OTHER = "other"


class TransactionType(str, enum.Enum):
    """交易类型枚举。"""
    BUY = "buy"
    SELL = "sell"
    DIVIDEND = "dividend"
    DEPOSIT = "deposit"
    WITHDRAWAL = "withdrawal"
    FEE = "fee"
    TRANSFER = "transfer"
    TAX_REFUND = "tax_refund"
    INTEREST = "interest"
    OTHER = "other"


class NormalizedAsset(Base):
    """标准化资产快照表 — 所有来源统一归一化后的资产记录。"""

    __tablename__ = "normalized_assets"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    source: Mapped[AssetSource] = mapped_column(Enum(AssetSource), nullable=False, index=True)
    category_id: Mapped[Optional[int]] = mapped_column(ForeignKey("asset_categories.id"), nullable=True, index=True)
    category_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    asset_type: Mapped[AssetType] = mapped_column(Enum(AssetType), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    symbol: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    value: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EUR")
    value_eur: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    value_cny: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    fx_rate_to_eur: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False, default=Decimal("1"))
    metadata_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_normalized_assets_source_recorded", "source", "recorded_at"),
    )


class FxRate(Base):
    """汇率缓存表 — 以 EUR 为基准的各币种汇率。"""

    __tablename__ = "fx_rates"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    base_currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EUR")
    target_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="ECB")
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    __table_args__ = (
        UniqueConstraint("base_currency", "target_currency", "fetched_at", name="uq_fx_rate_snapshot"),
        Index("ix_fx_rates_target_fetched", "target_currency", "fetched_at"),
    )


class PortfolioPosition(Base):
    """持仓台账 — Trade Republic 等投资组合的逐资产持仓。"""

    __tablename__ = "portfolio_positions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    source: Mapped[AssetSource] = mapped_column(Enum(AssetSource), nullable=False, default=AssetSource.TRADE_REPUBLIC)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    avg_cost: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False, default=Decimal("0"))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EUR")
    current_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 4), nullable=True)
    market_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 4), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("source", "symbol", name="uq_portfolio_position"),
    )


class PortfolioTransaction(Base):
    """投资组合交易历史 — 用于重建持仓。"""

    __tablename__ = "portfolio_transactions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    source: Mapped[AssetSource] = mapped_column(Enum(AssetSource), nullable=False, default=AssetSource.TRADE_REPUBLIC)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    transaction_type: Mapped[TransactionType] = mapped_column(Enum(TransactionType), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EUR")
    fees: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False, default=Decimal("0"))
    taxes: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False, default=Decimal("0"))
    external_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    metadata_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_portfolio_tx_external"),
    )


class AppSetting(Base):
    """应用集成配置 — 可在网页中更新，覆盖 .env 默认值。"""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class MaterializedAnalytics(Base):
    """预计算分析缓存表（JSON payload）。"""

    __tablename__ = "materialized_analytics"

    key: Mapped[str] = mapped_column(String(255), primary_key=True)
    version: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class TrPriceSnapshot(Base):
    """TR 报价快照 — 用于看板走势（每次打开看板或同步时追加）。"""

    __tablename__ = "tr_price_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    last_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 4), nullable=True)
    ask_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 4), nullable=True)
    bid_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 4), nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class PortfolioOverride(Base):
    """投资组合手动覆盖 — 当无法自动估值时使用手动总值。"""

    __tablename__ = "portfolio_overrides"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    source: Mapped[AssetSource] = mapped_column(Enum(AssetSource), nullable=False)
    total_value: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EUR")
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AssetCategory(Base):
    """用户自定义资产类目 — 如工商银行、支付宝、房产等。"""

    __tablename__ = "asset_categories"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    entries: Mapped[list["ManualAssetEntry"]] = relationship(back_populates="category")


class ManualAssetEntry(Base):
    """手动资产录入 — 归属用户自定义类目。"""

    __tablename__ = "manual_asset_entries"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("asset_categories.id"), nullable=False, index=True)
    asset_type: Mapped[AssetType] = mapped_column(Enum(AssetType), nullable=False, default=AssetType.CASH)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    category: Mapped["AssetCategory"] = relationship(back_populates="entries")

    __table_args__ = (
        UniqueConstraint("category_id", "name", name="uq_manual_entry_category_name"),
    )


class BalanceHistoryPoint(Base):
    """账户余额历史点 — 来自德银 CSV 导入（Umsätze 中的 Saldo 或余额快照 CSV）。"""

    __tablename__ = "balance_history_points"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    source: Mapped[AssetSource] = mapped_column(Enum(AssetSource), nullable=False, index=True)
    account_name: Mapped[str] = mapped_column(String(255), nullable=False)
    balance: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EUR")
    balance_eur: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    snapshot_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    external_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_balance_history_external"),
        Index("ix_balance_history_source_snapshot", "source", "snapshot_at"),
    )


class NetWorthSnapshot(Base):
    """净资产历史快照 — 用于趋势图表。"""

    __tablename__ = "net_worth_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    total_eur: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    total_cny: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    breakdown_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    fx_rates_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    snapshot_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class SourceSyncStatus(Base):
    """数据源同步状态 — 记录各来源最后更新时间。"""

    __tablename__ = "source_sync_status"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    source: Mapped[AssetSource] = mapped_column(Enum(AssetSource), nullable=False, unique=True)
    last_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_success_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="idle")
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class OAuthToken(Base):
    """OAuth 令牌存储 — PSD2 等需要 OAuth 的集成。"""

    __tablename__ = "oauth_tokens"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    access_token: Mapped[str] = mapped_column(Text, nullable=False)
    refresh_token: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    token_metadata: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
