/** 后端 API 客户端 */

import { demoRequest, demoSyncAll, demoSyncSource } from "@/demo/mock-api";
import { isDemoMode } from "@/demo/demo-mode";
import { getPrivacyMode, maskCurrency, maskNumber, maskPct, maskQuantity, maskWeight } from "./privacy-store";
import type {
  AssetCategory,
  AssetSource,
  CategoryCreate,
  CsvImportResult,
  DashboardData,
  DedupeResult,
  ManualAsset,
  ManualAssetCreate,
  ManualAssetUpdate,
  PortfolioOverrideCreate,
  PortfolioSummary,
  PortfolioTransaction,
  PortfolioTransactionCreate,
  SyncResult,
  TrLoginInitResult,
  TrStatus,
  FinapiStatus,
  FinapiConnectResult,
  DeutscheBankStatus,
  DeutscheBankAccountCreate,
  PdfImportResult,
  PayPalStatus,
  TrCompanyDetail,
  TrCompanySummary,
  TrInstrumentChartResponse,
  TrDashboardResponse,
  TrChartRange,
  TrDateBounds,
  TrPortfolioOverview,
  TrTimingReview,
  TrWatchlistItem,
  MarketSearchResult,
  IntegrationsSettings,
} from "./types";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

function parseApiError(status: number, body: string): Error {
  let detail = body;
  try {
    const parsed = JSON.parse(body) as { detail?: string | { msg?: string }[] };
    if (typeof parsed.detail === "string") {
      detail = parsed.detail;
    } else if (Array.isArray(parsed.detail) && parsed.detail[0]?.msg) {
      detail = parsed.detail[0].msg;
    }
  } catch {
    // keep raw body
  }
  if (status === 429) {
    return new Error(detail || "Trade Republic 请求过于频繁，请稍后再试");
  }
  return new Error(detail ? detail : `API 错误 (${status})`);
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  if (isDemoMode()) {
    return demoRequest<T>(path, options);
  }
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...options?.headers,
    },
  });

  if (!res.ok) {
    const error = await res.text();
    throw parseApiError(res.status, error);
  }

  return res.json();
}

export async function fetchDashboard(
  startDate?: string,
  endDate?: string
): Promise<DashboardData> {
  const params = new URLSearchParams();
  if (startDate) params.set("start_date", startDate);
  if (endDate) params.set("end_date", endDate);
  const qs = params.toString();
  return request<DashboardData>(`/api/v1/dashboard${qs ? `?${qs}` : ""}`);
}

export async function syncAll(): Promise<SyncResult[]> {
  if (isDemoMode()) return demoSyncAll();
  return request<SyncResult[]>("/api/v1/sync/all", { method: "POST" });
}

export async function syncSource(source: string): Promise<SyncResult> {
  if (isDemoMode()) return demoSyncSource(source);
  return request<SyncResult>(`/api/v1/sync/${source}`, { method: "POST" });
}

export async function finapiConnect(): Promise<FinapiConnectResult> {
  return request("/api/v1/integrations/finapi/connect", { method: "POST" });
}

export async function finapiStatus(): Promise<FinapiStatus> {
  return request("/api/v1/integrations/finapi/status");
}

export async function finapiSync(): Promise<SyncResult> {
  return request<SyncResult>("/api/v1/integrations/finapi/sync", { method: "POST" });
}

// --- 德意志银行（手动 + CSV）---

export async function deutscheBankStatus(): Promise<DeutscheBankStatus> {
  return request<DeutscheBankStatus>("/api/v1/integrations/deutsche-bank/status");
}

export async function fetchDeutscheBankAccounts(): Promise<ManualAsset[]> {
  return request<ManualAsset[]>("/api/v1/integrations/deutsche-bank/accounts");
}

export async function upsertDeutscheBankAccount(
  data: DeutscheBankAccountCreate
): Promise<ManualAsset> {
  return request<ManualAsset>("/api/v1/integrations/deutsche-bank/accounts", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export async function deutscheBankSync(): Promise<SyncResult> {
  return request<SyncResult>("/api/v1/integrations/deutsche-bank/sync", { method: "POST" });
}

async function importDeutscheBankCsv(
  path: string,
  file: File
): Promise<CsvImportResult> {
  const formData = new FormData();
  formData.append("file", file);

  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    body: formData,
  });

  if (!res.ok) {
    const error = await res.text();
    throw new Error(`API 错误 (${res.status}): ${error}`);
  }

  return res.json();
}

export async function importDeutscheBankUmsaetze(file: File): Promise<CsvImportResult> {
  return importDeutscheBankCsv("/api/v1/integrations/deutsche-bank/import-csv/umsaetze", file);
}

export async function importDeutscheBankBalanceHistory(file: File): Promise<CsvImportResult> {
  return importDeutscheBankCsv("/api/v1/integrations/deutsche-bank/import-csv/balance-history", file);
}

export async function importDeutscheBankPdf(file: File): Promise<PdfImportResult> {
  return importDeutscheBankPdfBatch([file]).then((results) => results[0]);
}

export async function importDeutscheBankPdfBatch(
  files: File[]
): Promise<PdfImportResult[]> {
  const formData = new FormData();
  for (const file of files) {
    formData.append("files", file);
  }

  const res = await fetch(`${API_BASE}/api/v1/integrations/deutsche-bank/import-pdf/batch`, {
    method: "POST",
    body: formData,
  });

  if (!res.ok) {
    const error = await res.text();
    throw new Error(`API 错误 (${res.status}): ${error}`);
  }

  return res.json();
}

// --- PayPal ---

export async function paypalStatus(): Promise<PayPalStatus> {
  return request<PayPalStatus>("/api/v1/integrations/paypal/status");
}

export async function paypalSync(): Promise<SyncResult> {
  return request<SyncResult>("/api/v1/integrations/paypal/sync", { method: "POST" });
}

export async function fetchPayPalTransactions(): Promise<PortfolioTransaction[]> {
  return fetchTransactions("paypal");
}

// --- 统一交易 API ---

export async function fetchTransactions(
  source: AssetSource,
  startDate?: string,
  endDate?: string
): Promise<PortfolioTransaction[]> {
  const params = new URLSearchParams({ source });
  if (startDate) params.set("start_date", startDate);
  if (endDate) params.set("end_date", endDate);
  return request<PortfolioTransaction[]>(`/api/v1/transactions?${params}`);
}

export function downloadTransactionsCsv(
  source: AssetSource,
  startDate?: string,
  endDate?: string
): void {
  const params = new URLSearchParams({ source });
  if (startDate) params.set("start_date", startDate);
  if (endDate) params.set("end_date", endDate);
  const url = `${API_BASE}/api/v1/transactions/export?${params}`;
  window.open(url, "_blank");
}

export async function dedupeTransactions(source: AssetSource): Promise<DedupeResult> {
  return request<DedupeResult>(`/api/v1/transactions/dedupe?source=${source}`, {
    method: "POST",
  });
}

export async function fetchDeutscheBankTransactions(): Promise<PortfolioTransaction[]> {
  return fetchTransactions("deutsche_bank");
}

// --- 自定义类目 ---

export async function fetchCategories(): Promise<AssetCategory[]> {
  return request<AssetCategory[]>("/api/v1/categories");
}

export async function createCategory(data: CategoryCreate): Promise<AssetCategory> {
  return request<AssetCategory>("/api/v1/categories", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export async function deleteCategory(id: number): Promise<void> {
  await request(`/api/v1/categories/${id}`, { method: "DELETE" });
}

export async function fetchCategoryAssets(categoryId: number): Promise<ManualAsset[]> {
  return request<ManualAsset[]>(`/api/v1/categories/${categoryId}/assets`);
}

export async function upsertCategoryAsset(
  categoryId: number,
  data: Omit<ManualAssetCreate, "category_id">
): Promise<ManualAsset> {
  return request<ManualAsset>(`/api/v1/categories/${categoryId}/assets`, {
    method: "POST",
    body: JSON.stringify({ ...data, category_id: categoryId }),
  });
}

export async function updateManualAsset(
  entryId: number,
  data: ManualAssetUpdate
): Promise<ManualAsset> {
  return request<ManualAsset>(`/api/v1/assets/manual/${entryId}`, {
    method: "PUT",
    body: JSON.stringify(data),
  });
}

export function formatCurrency(
  value: string | number,
  currency: string = "EUR"
): string {
  if (getPrivacyMode()) return maskCurrency(currency);
  const num = typeof value === "string" ? parseFloat(value) : value;
  return new Intl.NumberFormat("zh-CN", {
    style: "currency",
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num);
}

export function formatPct(value: string | number | null | undefined): string {
  if (getPrivacyMode()) return maskPct();
  if (value == null || value === "") return "—";
  const num = typeof value === "string" ? parseFloat(value) : value;
  if (Number.isNaN(num)) return "—";
  const sign = num >= 0 ? "+" : "";
  return `${sign}${num.toFixed(2)}%`;
}

/** 从 gain/loss 拆分字段中取带符号盈利率（loss 字段存的是绝对值，需转为负数）。 */
export function pickGainLossPct(
  gainPct: string | null | undefined,
  lossPct: string | null | undefined
): string | null {
  if (gainPct != null && gainPct !== "") return gainPct;
  if (lossPct != null && lossPct !== "") {
    const num = parseFloat(lossPct);
    if (!Number.isNaN(num)) return (-Math.abs(num)).toFixed(2);
  }
  return null;
}

/** 已清仓或持仓的总回报率（优先 total_return，回退 realized）。 */
export function pickTotalReturnPct(company: {
  total_return_gain_pct?: string | null;
  total_return_loss_pct?: string | null;
  total_return_pct?: string | null;
  realized_pnl_gain_pct?: string | null;
  realized_pnl_loss_pct?: string | null;
  realized_pnl_pct?: string | null;
}): string | null {
  return (
    pickGainLossPct(company.total_return_gain_pct, company.total_return_loss_pct) ??
    company.total_return_pct ??
    pickGainLossPct(company.realized_pnl_gain_pct, company.realized_pnl_loss_pct) ??
    company.realized_pnl_pct ??
    null
  );
}

export function pickTotalReturnAfterTaxPct(company: {
  total_return_after_tax_gain_pct?: string | null;
  total_return_after_tax_loss_pct?: string | null;
  total_return_after_tax_pct?: string | null;
  realized_pnl_after_tax_gain_pct?: string | null;
  realized_pnl_after_tax_loss_pct?: string | null;
  realized_pnl_after_tax_pct?: string | null;
}): string | null {
  return (
    pickGainLossPct(
      company.total_return_after_tax_gain_pct,
      company.total_return_after_tax_loss_pct
    ) ??
    company.total_return_after_tax_pct ??
    pickGainLossPct(
      company.realized_pnl_after_tax_gain_pct,
      company.realized_pnl_after_tax_loss_pct
    ) ??
    company.realized_pnl_after_tax_pct ??
    null
  );
}

export function isTrPositionClosed(quantityHeld: string | number): boolean {
  const qty = typeof quantityHeld === "string" ? parseFloat(quantityHeld) : quantityHeld;
  return !Number.isNaN(qty) && qty <= 0;
}

export function formatNumber(
  value: string | number | null | undefined,
  options?: { decimals?: number }
): string {
  if (getPrivacyMode()) return maskNumber();
  if (value == null || value === "") return "—";
  const num = typeof value === "string" ? parseFloat(value) : value;
  if (Number.isNaN(num)) return "—";
  if (options?.decimals != null) return num.toFixed(options.decimals);
  return String(num);
}

export function formatQuantity(value: string | number): string {
  if (getPrivacyMode()) return maskQuantity();
  const num = typeof value === "string" ? parseFloat(value) : value;
  if (Number.isNaN(num)) return "—";
  return num.toFixed(4);
}

export function formatWeight(value: number): string {
  if (getPrivacyMode()) return maskWeight();
  return `${value.toFixed(1)}%`;
}

export function formatCompactNumber(value: number): string {
  if (getPrivacyMode()) return maskNumber();
  return new Intl.NumberFormat("zh-CN", {
    notation: "compact",
    compactDisplay: "short",
  }).format(value);
}

export function formatDate(dateStr: string): string {
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(dateStr));
}

// --- Trade Republic 投资组合 ---

function trDateQuery(startDate?: string, endDate?: string): string {
  const params = new URLSearchParams();
  if (startDate) params.set("start_date", startDate);
  if (endDate) params.set("end_date", endDate);
  const q = params.toString();
  return q ? `&${q}` : "";
}

export async function fetchTrDateBounds(): Promise<TrDateBounds> {
  return request<TrDateBounds>("/api/v1/portfolio/date-bounds");
}

export async function fetchPortfolioSummary(): Promise<PortfolioSummary> {
  return request<PortfolioSummary>("/api/v1/portfolio/summary");
}

export async function fetchTrCompanies(
  startDate?: string,
  endDate?: string
): Promise<TrCompanySummary[]> {
  const q = trDateQuery(startDate, endDate).replace(/^&/, "?");
  return request<TrCompanySummary[]>(`/api/v1/portfolio/companies${q ? q : ""}`);
}

export async function fetchTrTimingReview(limit = 5): Promise<TrTimingReview> {
  return request<TrTimingReview>(`/api/v1/portfolio/timing-review?limit=${limit}`);
}

export async function fetchTrCompanyDetail(
  symbol: string,
  startDate?: string,
  endDate?: string
): Promise<TrCompanyDetail> {
  const q = trDateQuery(startDate, endDate).replace(/^&/, "?");
  return request<TrCompanyDetail>(
    `/api/v1/portfolio/companies/${encodeURIComponent(symbol)}${q ? q : ""}`
  );
}

export async function fetchPortfolioTransactions(): Promise<PortfolioTransaction[]> {
  return request<PortfolioTransaction[]>("/api/v1/portfolio/transactions");
}

export async function setPortfolioOverride(
  data: PortfolioOverrideCreate
): Promise<void> {
  await request("/api/v1/portfolio/override", {
    method: "POST",
    body: JSON.stringify({
      source: "trade_republic",
      currency: "EUR",
      ...data,
    }),
  });
}

export async function addPortfolioTransaction(
  data: PortfolioTransactionCreate
): Promise<void> {
  await request("/api/v1/portfolio/transactions", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export async function importPortfolioCsv(file: File): Promise<CsvImportResult> {
  const formData = new FormData();
  formData.append("file", file);

  const res = await fetch(`${API_BASE}/api/v1/portfolio/import-csv`, {
    method: "POST",
    body: formData,
  });

  if (!res.ok) {
    const error = await res.text();
    throw new Error(`API 错误 (${res.status}): ${error}`);
  }

  return res.json();
}

// --- Trade Republic 自动同步 (pytr) ---

export async function fetchTrStatus(): Promise<TrStatus> {
  return request<TrStatus>("/api/v1/integrations/trade-republic/status");
}

export async function trLoginInit(): Promise<TrLoginInitResult> {
  return request<TrLoginInitResult>("/api/v1/integrations/trade-republic/login/init", {
    method: "POST",
  });
}

export async function trLoginComplete(code: string): Promise<{ connected: boolean; message: string }> {
  return request("/api/v1/integrations/trade-republic/login/complete", {
    method: "POST",
    body: JSON.stringify({ code }),
  });
}

export async function trLoginResend(): Promise<{ message: string; countdown?: number }> {
  return request("/api/v1/integrations/trade-republic/login/resend", { method: "POST" });
}

export async function trSync(includeTransactions = false): Promise<SyncResult> {
  const q = includeTransactions ? "?include_transactions=true" : "";
  return request<SyncResult>(`/api/v1/integrations/trade-republic/sync${q}`, { method: "POST" });
}

export async function fetchTrPortfolioOverview(
  live = true,
  startDate?: string,
  endDate?: string
): Promise<TrPortfolioOverview> {
  return request<TrPortfolioOverview>(
    `/api/v1/portfolio/overview?live=${live}${trDateQuery(startDate, endDate)}`
  );
}

export async function fetchTrDashboard(historyDays = 30): Promise<TrDashboardResponse> {
  return request<TrDashboardResponse>(`/api/v1/portfolio/tr-dashboard?history_days=${historyDays}`);
}

export async function fetchTrInstrumentChart(
  symbol: string,
  range: TrChartRange = "1d",
  name?: string
): Promise<TrInstrumentChartResponse> {
  const params = new URLSearchParams({ range });
  if (name?.trim()) params.set("name", name.trim());
  return request<TrInstrumentChartResponse>(
    `/api/v1/portfolio/instruments/${encodeURIComponent(symbol)}/chart?${params}`
  );
}

export async function fetchMarketSearch(q: string, limit = 8): Promise<MarketSearchResult[]> {
  const params = new URLSearchParams({ q, limit: String(limit) });
  return request<MarketSearchResult[]>(`/api/v1/portfolio/market/search?${params}`);
}

export async function fetchTrWatchlist(): Promise<TrWatchlistItem[]> {
  return request<TrWatchlistItem[]>("/api/v1/portfolio/tr-watchlist");
}

export async function addTrWatchlistItem(symbol: string, name?: string): Promise<TrWatchlistItem[]> {
  return request<TrWatchlistItem[]>("/api/v1/portfolio/tr-watchlist", {
    method: "POST",
    body: JSON.stringify({ symbol, name: name || "" }),
  });
}

export async function removeTrWatchlistItem(symbol: string): Promise<TrWatchlistItem[]> {
  return request<TrWatchlistItem[]>(
    `/api/v1/portfolio/tr-watchlist/${encodeURIComponent(symbol)}`,
    { method: "DELETE" }
  );
}

export async function fetchIntegrationSettings(): Promise<IntegrationsSettings> {
  return request<IntegrationsSettings>("/api/v1/settings/integrations");
}

export async function updateIntegrationSettings(
  payload: Record<string, string | number | boolean>
): Promise<IntegrationsSettings> {
  return request<IntegrationsSettings>("/api/v1/settings/integrations", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}
