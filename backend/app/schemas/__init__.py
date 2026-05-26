"""Pydantic 请求/响应模式定义。"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

from app.models import AssetSource, AssetType, TransactionType


class NormalizedAssetOut(BaseModel):
    id: int
    source: AssetSource
    category_id: Optional[int] = None
    category_name: Optional[str] = None
    asset_type: AssetType
    name: str
    symbol: Optional[str] = None
    value: Decimal
    currency: str
    value_eur: Decimal
    value_cny: Decimal
    recorded_at: datetime

    model_config = {"from_attributes": True}


class SourceBreakdown(BaseModel):
    source: str
    source_label: str
    category_id: Optional[int] = None
    total_eur: Decimal
    total_cny: Decimal
    asset_count: int
    last_updated: Optional[datetime] = None


class NetWorthSummary(BaseModel):
    total_eur: Decimal
    total_cny: Decimal
    breakdown: List[SourceBreakdown]
    assets: List[NormalizedAssetOut]
    snapshot_at: datetime


class NetWorthHistoryPoint(BaseModel):
    snapshot_at: datetime
    total_eur: Decimal
    total_cny: Decimal
    breakdown: Dict[str, Decimal]


class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None


class CategoryUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None


class CategoryOut(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    asset_count: int = 0
    total_eur: Optional[Decimal] = None
    total_cny: Optional[Decimal] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ManualAssetCreate(BaseModel):
    category_id: int
    asset_type: AssetType = AssetType.CASH
    name: str = Field(..., min_length=1, max_length=255)
    value: Decimal = Field(..., gt=0)
    currency: str = Field(..., min_length=3, max_length=3)
    note: Optional[str] = None

    @field_validator("currency")
    @classmethod
    def uppercase_currency(cls, v: str) -> str:
        return v.upper()


class ManualAssetUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    value: Optional[Decimal] = Field(None, gt=0)
    currency: Optional[str] = Field(None, min_length=3, max_length=3)
    asset_type: Optional[AssetType] = None
    note: Optional[str] = None

    @field_validator("currency")
    @classmethod
    def uppercase_currency(cls, v: Optional[str]) -> Optional[str]:
        return v.upper() if v else v


class ManualAssetOut(BaseModel):
    id: int
    category_id: int
    category_name: str
    asset_type: AssetType
    name: str
    value: Decimal
    currency: str
    note: Optional[str] = None
    recorded_at: datetime

    model_config = {"from_attributes": True}


class PortfolioTransactionCreate(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=255)
    transaction_type: TransactionType
    quantity: Decimal = Field(..., gt=0)
    price: Decimal = Field(..., gt=0)
    currency: str = "EUR"
    fees: Decimal = Decimal("0")
    taxes: Decimal = Decimal("0")
    external_id: Optional[str] = None
    executed_at: datetime

    @field_validator("currency")
    @classmethod
    def uppercase_currency(cls, v: str) -> str:
        return v.upper()


class PortfolioTransactionOut(BaseModel):
    id: int
    source: AssetSource
    symbol: str
    name: str
    transaction_type: TransactionType
    quantity: Decimal
    price: Decimal
    total_amount: Decimal
    currency: str
    fees: Decimal
    taxes: Decimal = Decimal("0")
    external_id: Optional[str] = None
    executed_at: datetime

    model_config = {"from_attributes": True}


class PortfolioPositionOut(BaseModel):
    id: int
    symbol: str
    name: str
    quantity: Decimal
    avg_cost: Decimal
    currency: str
    current_price: Optional[Decimal] = None
    market_value: Optional[Decimal] = None
    updated_at: datetime

    model_config = {"from_attributes": True}


class PortfolioOverrideCreate(BaseModel):
    source: AssetSource = AssetSource.TRADE_REPUBLIC
    total_value: Decimal = Field(..., gt=0)
    currency: str = "EUR"
    note: Optional[str] = None

    @field_validator("currency")
    @classmethod
    def uppercase_currency(cls, v: str) -> str:
        return v.upper()


class PortfolioOverrideOut(BaseModel):
    id: int
    source: AssetSource
    total_value: Decimal
    currency: str
    note: Optional[str] = None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class PortfolioSummary(BaseModel):
    positions: List[PortfolioPositionOut]
    cash_balance: Optional[Decimal] = None
    total_market_value: Decimal
    override_active: bool
    override_value: Optional[Decimal] = None
    effective_total: Decimal


class TrCompanySummary(BaseModel):
    symbol: str
    name: str
    ticker: Optional[str] = None
    currency: str
    transaction_count: int
    buy_count: int
    sell_count: int
    quantity_held: Decimal
    avg_cost: Decimal
    current_price: Optional[Decimal] = None
    market_value: Optional[Decimal] = None
    total_invested: Decimal
    total_proceeds: Decimal
    realized_pnl: Decimal
    realized_pnl_after_tax: Decimal
    total_taxes_withheld: Decimal
    total_capital_gains_tax: Decimal
    total_solidarity_tax: Decimal
    total_tax_refunds: Decimal
    unrealized_pnl: Decimal
    total_pnl: Decimal
    unrealized_pnl_pct: Optional[Decimal] = None
    unrealized_gain_pct: Optional[Decimal] = None
    unrealized_loss_pct: Optional[Decimal] = None
    net_profit_after_tax_pct: Optional[Decimal] = None
    realized_pnl_pct: Optional[Decimal] = None
    realized_pnl_gain_pct: Optional[Decimal] = None
    realized_pnl_loss_pct: Optional[Decimal] = None
    realized_pnl_after_tax_pct: Optional[Decimal] = None
    realized_pnl_after_tax_gain_pct: Optional[Decimal] = None
    realized_pnl_after_tax_loss_pct: Optional[Decimal] = None
    total_return_pct: Optional[Decimal] = None
    total_return_gain_pct: Optional[Decimal] = None
    total_return_loss_pct: Optional[Decimal] = None
    total_return_after_tax_pct: Optional[Decimal] = None
    total_return_after_tax_gain_pct: Optional[Decimal] = None
    total_return_after_tax_loss_pct: Optional[Decimal] = None


class TrTimingReviewEntry(BaseModel):
    symbol: str
    name: str
    ticker: Optional[str] = None
    currency: str = "EUR"
    sell_at: datetime
    sell_price: Decimal
    current_price: Decimal
    sell_pnl: Decimal
    gap_amount: Decimal
    gap_pct: Decimal


class TrTimingReview(BaseModel):
    """卖飞榜：亏损卖出后现价更高；逃顶榜：盈利卖出后现价更低。"""
    sell_too_early: List[TrTimingReviewEntry]
    sell_well_timed: List[TrTimingReviewEntry]


class TrCompanyTransactionRow(BaseModel):
    id: int
    executed_at: datetime
    transaction_type: TransactionType
    quantity: Decimal
    price: Decimal
    total_amount: Decimal
    currency: str
    fees: Decimal
    taxes: Optional[Decimal] = None
    capital_gains_tax: Optional[Decimal] = None
    solidarity_tax: Optional[Decimal] = None
    pnl_impact: Optional[Decimal] = None
    net_pnl_after_tax: Optional[Decimal] = None
    cumulative_realized_pnl: Decimal
    cumulative_realized_pnl_after_tax: Decimal
    quantity_after: Decimal


class TrCompanyDetail(BaseModel):
    summary: TrCompanySummary
    transactions: List[TrCompanyTransactionRow]
    ask_price: Optional[Decimal] = None
    bid_price: Optional[Decimal] = None
    quote_exchange: Optional[str] = None
    pe_ratio: Optional[Decimal] = None
    forward_pe: Optional[Decimal] = None
    pe_error: Optional[str] = None
    tr_api_transactions: bool = False


class TrLiquidationPosition(BaseModel):
    symbol: str
    name: str
    currency: str
    quantity_held: Decimal
    avg_cost: Decimal
    current_price: Optional[Decimal] = None
    market_value: Optional[Decimal] = None
    cost_basis: Decimal
    unrealized_pnl: Decimal
    unrealized_pnl_after_tax: Decimal
    liquidation_estimated_tax: Decimal
    liquidation_capital_tax: Decimal
    liquidation_solidarity_tax: Decimal
    liquidation_sell_fee: Decimal
    liquidation_net_proceeds: Decimal
    asset_class: str
    weight_pct: Decimal
    unrealized_pnl_pct: Optional[Decimal] = None
    unrealized_gain_pct: Optional[Decimal] = None
    unrealized_loss_pct: Optional[Decimal] = None
    net_profit_after_tax_pct: Optional[Decimal] = None


class TrLiquidationScenario(BaseModel):
    positions_gross: Decimal
    cash_balance: Decimal
    total_gross: Decimal
    estimated_sell_fees: Decimal
    estimated_capital_gains_tax: Decimal
    estimated_solidarity_tax: Decimal
    total_estimated_tax: Decimal
    net_after_liquidation: Decimal
    note: str


class TrOverviewSummary(BaseModel):
    held_count: int
    traded_count: int
    transaction_count: int = 0
    total_market_value: Decimal
    total_cost_basis: Decimal
    cash_balance: Decimal
    total_portfolio_value: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    realized_pnl_after_tax: Decimal
    total_pnl_after_tax_estimate: Decimal
    buy_count: int
    sell_count: int
    concentration_hhi: Decimal
    unrealized_pnl_pct: Optional[Decimal] = None
    unrealized_gain_pct: Optional[Decimal] = None
    unrealized_loss_pct: Optional[Decimal] = None
    net_profit_after_tax_pct: Optional[Decimal] = None


class TrCurrentSummary(BaseModel):
    held_count: int
    total_market_value: Decimal
    total_cost_basis: Decimal
    cash_balance: Decimal
    total_portfolio_value: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    realized_pnl_after_tax: Decimal
    expected_total_pnl: Decimal
    expected_total_pnl_after_tax: Decimal
    total_pnl_after_tax_estimate: Decimal
    concentration_hhi: Decimal
    unrealized_pnl_pct: Optional[Decimal] = None
    unrealized_gain_pct: Optional[Decimal] = None
    unrealized_loss_pct: Optional[Decimal] = None
    expected_total_pnl_pct: Optional[Decimal] = None
    net_profit_after_tax_pct: Optional[Decimal] = None


class TrPeriodSummary(BaseModel):
    transaction_count: int
    traded_count: int
    buy_count: int
    sell_count: int
    realized_pnl: Decimal
    realized_pnl_after_tax: Decimal
    total_invested: Decimal
    total_proceeds: Decimal
    period_net_pnl: Decimal


class TrCashFlowSummary(BaseModel):
    total_deposits: Decimal
    total_withdrawals: Decimal
    net_funding: Decimal
    roi_pct: Optional[Decimal] = None
    roi_denominator: Decimal


class TrIncomeCostsSummary(BaseModel):
    total_fees: Decimal
    total_dividends_gross: Decimal
    total_dividends_net: Decimal
    total_interest_gross: Decimal
    total_interest_net: Decimal


class TrTaxSummaryOverview(BaseModel):
    total_taxes_withheld: Decimal
    total_tax_refunds: Decimal
    net_tax_paid: Decimal
    effective_tax_rate_pct: Optional[Decimal] = None
    pending_liquidation_tax: Decimal


class TrAllocationSlice(BaseModel):
    label: str
    value: Decimal
    weight_pct: Decimal
    symbol: Optional[str] = None
    name: Optional[str] = None


class TrMonthlyPnlPoint(BaseModel):
    month: str
    pnl_after_tax: Decimal


class TrPeriodAnalytics(BaseModel):
    start: Optional[str] = None
    end: Optional[str] = None
    filtered: bool = False
    summary: TrPeriodSummary
    cash_flow: TrCashFlowSummary
    income_costs: TrIncomeCostsSummary
    tax_summary: TrTaxSummaryOverview
    monthly_pnl: List[TrMonthlyPnlPoint]
    winners: List[TrCompanySummary]
    losers: List[TrCompanySummary]


class TrCurrentSnapshot(BaseModel):
    snapshot_at: Optional[datetime] = None
    summary: TrCurrentSummary
    liquidation: TrLiquidationScenario
    positions: List[TrLiquidationPosition]
    asset_class_allocation: List[TrAllocationSlice]
    top_holdings: List[TrAllocationSlice]


class TrDateBounds(BaseModel):
    min: Optional[str] = None
    max: Optional[str] = None


class TrPortfolioOverview(BaseModel):
    currency: str
    last_sync_at: Optional[datetime] = None
    date_bounds: TrDateBounds = TrDateBounds()
    period: TrPeriodAnalytics
    current: TrCurrentSnapshot


class TrPriceHistoryPoint(BaseModel):
    recorded_at: str
    price: Decimal


class TrChartPoint(BaseModel):
    recorded_at: str
    price: Decimal
    ma50: Optional[Decimal] = None


class TrInstrumentChartResponse(BaseModel):
    symbol: str
    range: str
    range_label: str
    current_price: Optional[Decimal] = None
    change_amount: Optional[Decimal] = None
    change_pct: Optional[Decimal] = None
    pe_ratio: Optional[Decimal] = None
    forward_pe: Optional[Decimal] = None
    points: List[TrChartPoint] = []
    error: Optional[str] = None
    chart_note: Optional[str] = None


class MarketSearchResult(BaseModel):
    symbol: str
    name: str
    exchange: str = ""
    quoteType: str = ""


class TrDashboardInstrument(BaseModel):
    symbol: str
    name: str
    source: str
    symbol_kind: Optional[str] = None
    quantity: Optional[Decimal] = None
    avg_cost: Optional[Decimal] = None
    current_price: Optional[Decimal] = None
    ask_price: Optional[Decimal] = None
    bid_price: Optional[Decimal] = None
    change_amount: Optional[Decimal] = None
    change_pct: Optional[Decimal] = None
    history: List[TrPriceHistoryPoint] = []


class TrDashboardResponse(BaseModel):
    updated_at: str
    holdings: List[TrDashboardInstrument]
    watchlist: List[TrDashboardInstrument]
    chart_note: str = ""


class TrWatchlistItem(BaseModel):
    symbol: str
    name: str = ""
    kind: Optional[str] = None


class TrWatchlistUpdate(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=64)
    name: str = Field(default="", max_length=255)


class IntegrationFieldOut(BaseModel):
    key: str
    label: str
    type: str
    secret: bool
    value: str
    configured: bool
    source: str


class IntegrationConfigOut(BaseModel):
    id: str
    label: str
    fields: List[IntegrationFieldOut]


class IntegrationsSettingsResponse(BaseModel):
    integrations: List[IntegrationConfigOut]
    status: Dict[str, Any]
    updated_at: str


class SourceSyncStatusOut(BaseModel):
    source: AssetSource
    source_label: str
    last_sync_at: Optional[datetime] = None
    last_success_at: Optional[datetime] = None
    status: str
    error_message: Optional[str] = None

    model_config = {"from_attributes": True}


class FxRateOut(BaseModel):
    target_currency: str
    rate: Decimal
    fetched_at: datetime

    model_config = {"from_attributes": True}


class SyncResult(BaseModel):
    source: AssetSource
    success: bool
    message: str
    assets_synced: int = 0


class CsvImportResult(BaseModel):
    imported: int
    skipped: int
    updated: int = 0
    errors: List[str]


class DedupeResult(BaseModel):
    removed: int
    kept: int
    message: str


class DeutscheBankAccountCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    value: Decimal = Field(..., gt=0)
    currency: str = Field(default="EUR", min_length=3, max_length=3)
    note: Optional[str] = None

    @field_validator("currency")
    @classmethod
    def uppercase_currency(cls, v: str) -> str:
        return v.upper()


class DeutscheBankStatus(BaseModel):
    mode: str
    account_count: int
    transaction_count: int
    balance_history_count: int
    total_eur: Decimal
    message: str


class PdfImportResult(BaseModel):
    imported: int
    skipped: int
    errors: List[str]
    format: str = "unknown"
    transactions_parsed: int = 0
    warnings: List[str] = []
    balance_updated: bool = False


class DashboardResponse(BaseModel):
    net_worth: NetWorthSummary
    history: List[NetWorthHistoryPoint]
    sync_status: List[SourceSyncStatusOut]
    fx_rates: Dict[str, Decimal]
