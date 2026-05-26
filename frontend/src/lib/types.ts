/** API 类型定义 */

export type AssetSource =
  | "deutsche_bank"
  | "paypal"
  | "trade_republic"
  | "custom";

export type AssetType =
  | "cash"
  | "stock"
  | "etf"
  | "bond"
  | "crypto"
  | "real_estate"
  | "other";

export interface NormalizedAsset {
  id: number;
  source: AssetSource;
  category_id: number | null;
  category_name: string | null;
  asset_type: AssetType;
  name: string;
  symbol: string | null;
  value: string;
  currency: string;
  value_eur: string;
  value_cny: string;
  recorded_at: string;
}

export interface SourceBreakdown {
  source: string;
  source_label: string;
  category_id: number | null;
  total_eur: string;
  total_cny: string;
  asset_count: number;
  last_updated: string | null;
}

export interface NetWorthSummary {
  total_eur: string;
  total_cny: string;
  breakdown: SourceBreakdown[];
  assets: NormalizedAsset[];
  snapshot_at: string;
}

export interface NetWorthHistoryPoint {
  snapshot_at: string;
  total_eur: string;
  total_cny: string;
  breakdown: Record<string, string>;
}

export interface SourceSyncStatus {
  source: AssetSource;
  source_label: string;
  last_sync_at: string | null;
  last_success_at: string | null;
  status: string;
  error_message: string | null;
}

export interface DashboardData {
  net_worth: NetWorthSummary;
  history: NetWorthHistoryPoint[];
  sync_status: SourceSyncStatus[];
  fx_rates: Record<string, string>;
}

export interface AssetCategory {
  id: number;
  name: string;
  description: string | null;
  asset_count: number;
  total_eur: string | null;
  total_cny: string | null;
  created_at: string;
  updated_at: string;
}

export interface ManualAsset {
  id: number;
  category_id: number;
  category_name: string;
  asset_type: AssetType;
  name: string;
  value: string;
  currency: string;
  note: string | null;
  recorded_at: string;
}

export interface ManualAssetCreate {
  category_id: number;
  asset_type?: AssetType;
  name: string;
  value: number;
  currency: string;
  note?: string;
}

export interface ManualAssetUpdate {
  name?: string;
  value?: number;
  currency?: string;
  asset_type?: AssetType;
  note?: string;
}

export interface CategoryCreate {
  name: string;
  description?: string;
}

export interface SyncResult {
  source: AssetSource;
  success: boolean;
  message: string;
  assets_synced: number;
}

export type TransactionType =
  | "buy"
  | "sell"
  | "deposit"
  | "withdrawal"
  | "dividend"
  | "fee"
  | "transfer"
  | "tax_refund"
  | "interest"
  | "other";

export interface PortfolioTransaction {
  id: number;
  source: AssetSource;
  symbol: string;
  name: string;
  transaction_type: TransactionType;
  quantity: string;
  price: string;
  total_amount: string;
  currency: string;
  fees: string;
  external_id?: string | null;
  executed_at: string;
}

export interface PortfolioPosition {
  id: number;
  symbol: string;
  name: string;
  quantity: string;
  avg_cost: string;
  currency: string;
  current_price: string | null;
  market_value: string | null;
  updated_at: string;
}

export interface PortfolioSummary {
  positions: PortfolioPosition[];
  cash_balance: string | null;
  total_market_value: string;
  override_active: boolean;
  override_value: string | null;
  effective_total: string;
}

export interface PortfolioOverrideCreate {
  source?: AssetSource;
  total_value: number;
  currency?: string;
  note?: string;
}

export interface PortfolioTransactionCreate {
  symbol: string;
  name: string;
  transaction_type: TransactionType;
  quantity: number;
  price: number;
  currency?: string;
  fees?: number;
  executed_at: string;
}

export interface CsvImportResult {
  imported: number;
  skipped: number;
  errors: string[];
}

export interface TrTimingReviewEntry {
  symbol: string;
  name: string;
  ticker?: string | null;
  currency: string;
  sell_at: string;
  sell_price: string;
  current_price: string;
  sell_pnl: string;
  gap_amount: string;
  gap_pct: string;
}

export interface TrTimingReview {
  sell_too_early: TrTimingReviewEntry[];
  sell_well_timed: TrTimingReviewEntry[];
}

export interface TrCompanySummary {
  symbol: string;
  name: string;
  ticker?: string | null;
  currency: string;
  transaction_count: number;
  buy_count: number;
  sell_count: number;
  quantity_held: string;
  avg_cost: string;
  current_price: string | null;
  market_value: string | null;
  total_invested: string;
  total_proceeds: string;
  realized_pnl: string;
  realized_pnl_after_tax: string;
  total_taxes_withheld: string;
  total_capital_gains_tax: string;
  total_solidarity_tax: string;
  total_tax_refunds: string;
  unrealized_pnl: string;
  total_pnl: string;
  unrealized_pnl_pct?: string | null;
  unrealized_gain_pct?: string | null;
  unrealized_loss_pct?: string | null;
  net_profit_after_tax_pct?: string | null;
  realized_pnl_pct?: string | null;
  realized_pnl_gain_pct?: string | null;
  realized_pnl_loss_pct?: string | null;
  realized_pnl_after_tax_pct?: string | null;
  realized_pnl_after_tax_gain_pct?: string | null;
  realized_pnl_after_tax_loss_pct?: string | null;
  total_return_pct?: string | null;
  total_return_gain_pct?: string | null;
  total_return_loss_pct?: string | null;
  total_return_after_tax_pct?: string | null;
  total_return_after_tax_gain_pct?: string | null;
  total_return_after_tax_loss_pct?: string | null;
}

export interface TrCompanyTransactionRow {
  id: number;
  executed_at: string;
  transaction_type: TransactionType;
  quantity: string;
  price: string;
  total_amount: string;
  currency: string;
  fees: string;
  taxes: string | null;
  capital_gains_tax: string | null;
  solidarity_tax: string | null;
  pnl_impact: string | null;
  net_pnl_after_tax: string | null;
  cumulative_realized_pnl: string;
  cumulative_realized_pnl_after_tax: string;
  quantity_after: string;
}

export interface TrCompanyDetail {
  summary: TrCompanySummary;
  transactions: TrCompanyTransactionRow[];
  ask_price: string | null;
  bid_price: string | null;
  quote_exchange: string | null;
  pe_ratio?: string | null;
  forward_pe?: string | null;
  pe_error?: string | null;
  tr_api_transactions?: boolean;
}

export interface TrLiquidationPosition extends TrCompanySummary {
  cost_basis: string;
  unrealized_pnl_after_tax: string;
  liquidation_estimated_tax: string;
  liquidation_capital_tax: string;
  liquidation_solidarity_tax: string;
  liquidation_sell_fee: string;
  liquidation_net_proceeds: string;
  asset_class: string;
  weight_pct: string;
}

export interface TrLiquidationScenario {
  positions_gross: string;
  cash_balance: string;
  total_gross: string;
  estimated_sell_fees: string;
  estimated_capital_gains_tax: string;
  estimated_solidarity_tax: string;
  total_estimated_tax: string;
  net_after_liquidation: string;
  note: string;
}

export interface TrOverviewSummary {
  held_count: number;
  traded_count: number;
  transaction_count?: number;
  total_market_value: string;
  total_cost_basis: string;
  cash_balance: string;
  total_portfolio_value: string;
  unrealized_pnl: string;
  realized_pnl: string;
  realized_pnl_after_tax: string;
  total_pnl_after_tax_estimate: string;
  buy_count: number;
  sell_count: number;
  concentration_hhi: string;
  unrealized_pnl_pct?: string | null;
  unrealized_gain_pct?: string | null;
  unrealized_loss_pct?: string | null;
  net_profit_after_tax_pct?: string | null;
}

export interface TrCashFlowSummary {
  total_deposits: string;
  total_withdrawals: string;
  net_funding: string;
  roi_pct: string | null;
  roi_denominator: string;
}

export interface TrIncomeCostsSummary {
  total_fees: string;
  total_dividends_gross: string;
  total_dividends_net: string;
  total_interest_gross: string;
  total_interest_net: string;
}

export interface TrTaxSummaryOverview {
  total_taxes_withheld: string;
  total_tax_refunds: string;
  net_tax_paid: string;
  effective_tax_rate_pct: string | null;
  pending_liquidation_tax: string;
}

export interface TrAllocationSlice {
  label?: string;
  symbol?: string;
  name?: string;
  value: string;
  weight_pct: string;
}

export interface TrMonthlyPnlPoint {
  month: string;
  pnl_after_tax: string;
}

export interface TrDateBounds {
  min: string | null;
  max: string | null;
}

export interface TrCurrentSummary {
  held_count: number;
  total_market_value: string;
  total_cost_basis: string;
  cash_balance: string;
  total_portfolio_value: string;
  unrealized_pnl: string;
  realized_pnl: string;
  realized_pnl_after_tax: string;
  expected_total_pnl: string;
  expected_total_pnl_after_tax: string;
  total_pnl_after_tax_estimate: string;
  concentration_hhi: string;
  unrealized_pnl_pct?: string | null;
  unrealized_gain_pct?: string | null;
  unrealized_loss_pct?: string | null;
  expected_total_pnl_pct?: string | null;
  net_profit_after_tax_pct?: string | null;
}

export interface TrPeriodSummary {
  transaction_count: number;
  traded_count: number;
  buy_count: number;
  sell_count: number;
  realized_pnl: string;
  realized_pnl_after_tax: string;
  total_invested: string;
  total_proceeds: string;
  period_net_pnl: string;
}

export interface TrPeriodAnalytics {
  start: string | null;
  end: string | null;
  filtered: boolean;
  summary: TrPeriodSummary;
  cash_flow: TrCashFlowSummary;
  income_costs: TrIncomeCostsSummary;
  tax_summary: TrTaxSummaryOverview;
  monthly_pnl: TrMonthlyPnlPoint[];
  winners: TrCompanySummary[];
  losers: TrCompanySummary[];
}

export interface TrCurrentSnapshot {
  snapshot_at: string | null;
  summary: TrCurrentSummary;
  liquidation: TrLiquidationScenario;
  positions: TrLiquidationPosition[];
  asset_class_allocation: TrAllocationSlice[];
  top_holdings: TrAllocationSlice[];
}

export interface TrPortfolioOverview {
  currency: string;
  last_sync_at: string | null;
  date_bounds?: TrDateBounds;
  period: TrPeriodAnalytics;
  current: TrCurrentSnapshot;
}

export interface TrPriceHistoryPoint {
  recorded_at: string;
  price: string;
}

export interface TrChartPoint {
  recorded_at: string;
  price: string;
  ma50?: string | null;
}

export type TrChartRange = "1d" | "1w" | "1m" | "1y" | "max";

export interface TrInstrumentChartResponse {
  symbol: string;
  range: TrChartRange;
  range_label: string;
  current_price?: string | null;
  change_amount?: string | null;
  change_pct?: string | null;
  pe_ratio?: string | null;
  forward_pe?: string | null;
  points: TrChartPoint[];
  error?: string | null;
  chart_note?: string | null;
}

export interface MarketSearchResult {
  symbol: string;
  name: string;
  exchange: string;
  quoteType: string;
}

export interface TrDashboardInstrument {
  symbol: string;
  name: string;
  source: string;
  symbol_kind?: string | null;
  quantity?: string | null;
  avg_cost?: string | null;
  current_price?: string | null;
  ask_price?: string | null;
  bid_price?: string | null;
  change_amount?: string | null;
  change_pct?: string | null;
  history: TrPriceHistoryPoint[];
}

export interface TrDashboardResponse {
  updated_at: string;
  holdings: TrDashboardInstrument[];
  watchlist: TrDashboardInstrument[];
  chart_note?: string;
}

export interface TrWatchlistItem {
  symbol: string;
  name: string;
  kind?: string | null;
}

export interface IntegrationField {
  key: string;
  label: string;
  type: string;
  secret: boolean;
  value: string;
  configured: boolean;
  source: string;
}

export interface IntegrationConfig {
  id: string;
  label: string;
  fields: IntegrationField[];
}

export interface IntegrationsSettings {
  integrations: IntegrationConfig[];
  status: Record<string, boolean | string>;
  updated_at: string;
}

export interface DedupeResult {
  removed: number;
  kept: number;
  message: string;
}

export interface TrStatus {
  configured: boolean;
  connected: boolean;
  phone_masked?: string;
  auto_sync_hours?: number;
  message: string;
}

export interface TrLoginInitResult {
  connected: boolean;
  needs_code?: boolean;
  countdown?: number;
  message?: string;
}

export interface FinapiAccount {
  name?: string;
  iban?: string;
  balance?: number;
  currency?: string;
  bank?: string;
}

export interface FinapiStatus {
  configured: boolean;
  connected: boolean;
  account_count?: number;
  accounts?: FinapiAccount[];
  mode?: "sandbox" | "live";
  message?: string;
}

export interface FinapiConnectResult {
  web_form_url: string;
  web_form_id?: string;
  expires_at?: string;
  instructions: string;
}

export interface PayPalStatus {
  configured: boolean;
  authorized: boolean;
  transaction_search_enabled: boolean;
  balance_api_available: boolean;
  mode: string;
  transaction_count: number;
  sync_transactions: boolean;
  lookback_days?: number;
  message: string;
  setup_guide?: string;
}

export interface DeutscheBankStatus {
  mode: string;
  account_count: number;
  transaction_count: number;
  balance_history_count: number;
  total_eur: string;
  message: string;
}

export interface DeutscheBankAccountCreate {
  name: string;
  value: number;
  currency?: string;
  note?: string;
}

export interface PdfImportResult {
  imported: number;
  skipped: number;
  errors: string[];
  format: string;
  transactions_parsed: number;
  warnings: string[];
  balance_updated?: boolean;
}

export const SOURCE_LABELS: Record<AssetSource, string> = {
  deutsche_bank: "德意志银行",
  paypal: "PayPal",
  trade_republic: "Trade Republic",
  custom: "自定义类目",
};

export const SOURCE_COLORS: Record<AssetSource, string> = {
  deutsche_bank: "#2563eb",
  paypal: "#0070ba",
  trade_republic: "#000000",
  custom: "#6b7280",
};

/** 根据类目 ID 生成稳定的展示颜色 */
export function getCategoryColor(categoryId: number | null, label: string): string {
  if (categoryId === null) return "#6b7280";
  const palette = [
    "#c8102e", "#1677ff", "#07c160", "#f59e0b",
    "#8b5cf6", "#ec4899", "#14b8a6", "#6366f1",
  ];
  return palette[categoryId % palette.length];
}

export function getBreakdownKey(item: SourceBreakdown): string {
  return item.category_id !== null ? `category:${item.category_id}` : item.source;
}
