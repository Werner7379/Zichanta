"use client";

import { fetchTrPortfolioOverview, formatCurrency, formatDate, formatNumber, formatPct, formatQuantity, formatWeight, pickGainLossPct } from "@/lib/api";
import { useTrDateRangeContext } from "@/contexts/TrDateRangeContext";
import { useAppBasePath } from "@/hooks/useAppBasePath";
import { trKeys, useTrOverviewQuery } from "@/hooks/useTrQueries";
import type { TrCompanySummary, TrCurrentSnapshot } from "@/lib/types";
import {
  RefreshCw,
  TrendingDown,
  TrendingUp,
  Wallet,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

const CLASS_COLORS: Record<string, string> = {
  STOCK: "#3b82f6",
  FUND: "#8b5cf6",
  DERIVATIVE: "#f59e0b",
};

function StatCard({
  label,
  value,
  sub,
  positive,
}: {
  label: string;
  value: string;
  sub?: string;
  positive?: boolean;
}) {
  return (
    <div className="bg-white rounded-2xl border border-gray-100 p-4 shadow-sm">
      <p className="text-xs text-gray-500 mb-1">{label}</p>
      <p
        className={`text-xl font-bold ${
          positive === undefined ? "text-gray-900" : positive ? "text-green-600" : "text-red-600"
        }`}
      >
        {value}
      </p>
      {sub && <p className="text-xs text-gray-400 mt-1">{sub}</p>}
    </div>
  );
}

function PnlCell({ value }: { value: string }) {
  const num = parseFloat(value);
  const positive = num >= 0;
  return (
    <span className={`font-medium ${positive ? "text-green-600" : "text-red-600"}`}>
      {positive ? "+" : ""}
      {formatCurrency(num, "EUR")}
    </span>
  );
}

function PctCell({
  value,
  variant = "neutral",
}: {
  value: string | null | undefined;
  variant?: "gain" | "loss" | "neutral";
}) {
  if (value == null || value === "") {
    return <span className="text-gray-300">—</span>;
  }
  const num = parseFloat(value);
  const signed =
    variant === "loss" ? -Math.abs(num) : variant === "gain" ? Math.abs(num) : num;
  const color =
    variant === "gain"
      ? "text-green-600"
      : variant === "loss"
        ? "text-red-600"
        : signed >= 0
          ? "text-green-600"
          : "text-red-600";
  return <span className={`font-medium tabular-nums ${color}`}>{formatPct(signed)}</span>;
}

function UnifiedPctCell({
  gainPct,
  lossPct,
}: {
  gainPct: string | null | undefined;
  lossPct: string | null | undefined;
}) {
  if (gainPct) {
    return <PctCell value={gainPct} variant="gain" />;
  }
  if (lossPct) {
    return <PctCell value={lossPct} variant="loss" />;
  }
  return <span className="text-gray-300">—</span>;
}

const ASSET_CLASS_LABELS: Record<string, string> = {
  STOCK: "股票",
  FUND: "基金",
  DERIVATIVE: "衍生品",
};

function AssetClassBadge({ assetClass }: { assetClass: string }) {
  const color = CLASS_COLORS[assetClass] || "#94a3b8";
  return (
    <span
      className="inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-medium text-white"
      style={{ backgroundColor: color }}
    >
      {ASSET_CLASS_LABELS[assetClass] || assetClass}
    </span>
  );
}

function HoldingNameCell({
  name,
  symbol,
  assetClass,
}: {
  name: string;
  symbol: string;
  assetClass: string;
}) {
  const base = useAppBasePath();
  return (
    <div className="min-w-0 max-w-[220px]">
      <Link
        href={`${base}/tr/companies/${encodeURIComponent(symbol)}`}
        className="block font-medium text-gray-900 hover:text-primary-600 truncate"
        title={name}
      >
        {name}
      </Link>
      <div className="mt-1 flex items-center gap-2 min-w-0">
        <span className="text-[11px] text-gray-400 font-mono truncate" title={symbol}>
          {symbol}
        </span>
        <AssetClassBadge assetClass={assetClass} />
      </div>
    </div>
  );
}

function HoldingCard({
  position: p,
}: {
  position: TrCurrentSnapshot["positions"][number];
}) {
  return (
    <div className="rounded-xl border border-gray-100 bg-gray-50/40 p-4 space-y-3">
      <div className="flex items-start justify-between gap-3">
        <HoldingNameCell name={p.name} symbol={p.symbol} assetClass={p.asset_class} />
        <div className="text-right shrink-0">
          <p className="text-xs text-gray-500">占比</p>
          <p className="text-sm font-semibold text-gray-700 tabular-nums">{formatWeight(parseFloat(p.weight_pct))}</p>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 text-sm">
        <div>
          <p className="text-xs text-gray-500">市值</p>
          <p className="font-medium tabular-nums">{formatCurrency(p.market_value || "0", "EUR")}</p>
        </div>
        <div>
          <p className="text-xs text-gray-500">成本</p>
          <p className="font-medium tabular-nums">{formatCurrency(p.cost_basis, "EUR")}</p>
        </div>
        <div>
          <p className="text-xs text-gray-500">浮盈亏</p>
          <PnlCell value={p.unrealized_pnl} />
        </div>
        <div>
          <p className="text-xs text-gray-500">盈亏比例</p>
          <UnifiedPctCell gainPct={p.unrealized_gain_pct} lossPct={p.unrealized_loss_pct} />
        </div>
        <div>
          <p className="text-xs text-gray-500">总盈亏比例</p>
          <UnifiedPctCell
            gainPct={p.total_return_gain_pct}
            lossPct={p.total_return_loss_pct}
          />
        </div>
        <div>
          <p className="text-xs text-gray-500">税后盈利</p>
          <PctCell
            value={pickGainLossPct(
              p.total_return_after_tax_gain_pct,
              p.total_return_after_tax_loss_pct
            ) ?? p.net_profit_after_tax_pct}
          />
        </div>
        <div>
          <p className="text-xs text-gray-500">持仓数量</p>
          <p className="font-medium tabular-nums">{formatQuantity(p.quantity_held)}</p>
        </div>
      </div>

      <div className="flex items-center justify-between gap-3 pt-3 border-t border-gray-100 text-sm">
        <div>
          <p className="text-xs text-gray-500">预估预扣税</p>
          <p className="text-red-600 font-medium tabular-nums">
            −{formatCurrency(p.liquidation_estimated_tax, "EUR")}
          </p>
        </div>
        <div className="text-right">
          <p className="text-xs text-gray-500">卖后净到手</p>
          <p className="font-semibold text-gray-900 tabular-nums">
            {formatCurrency(p.liquidation_net_proceeds, "EUR")}
          </p>
        </div>
      </div>
    </div>
  );
}

function Th({
  children,
  align = "left",
  className = "",
  title,
}: {
  children: ReactNode;
  align?: "left" | "right";
  className?: string;
  title?: string;
}) {
  return (
    <th
      title={title}
      className={`py-3 px-3 text-xs font-semibold uppercase tracking-wide text-gray-500 whitespace-nowrap ${
        align === "right" ? "text-right" : "text-left"
      } ${className}`}
    >
      {children}
    </th>
  );
}

function SectionHeader({
  title,
  subtitle,
  badge,
  badgeTone = "blue",
}: {
  title: string;
  subtitle?: string;
  badge?: string;
  badgeTone?: "blue" | "emerald" | "amber";
}) {
  const badgeClass =
    badgeTone === "emerald"
      ? "bg-emerald-50 text-emerald-700 border-emerald-100"
      : badgeTone === "amber"
        ? "bg-amber-50 text-amber-700 border-amber-100"
        : "bg-blue-50 text-blue-700 border-blue-100";

  return (
    <div className="flex items-start justify-between gap-4">
      <div>
        <div className="flex items-center gap-2 flex-wrap">
          <h2 className="text-lg font-semibold text-gray-900">{title}</h2>
          {badge && (
            <span className={`text-xs px-2 py-0.5 rounded-full border ${badgeClass}`}>
              {badge}
            </span>
          )}
        </div>
        {subtitle && <p className="text-sm text-gray-500 mt-1">{subtitle}</p>}
      </div>
    </div>
  );
}

function PnlRankItem({
  rank,
  item,
  variant,
  pnlValue,
  usePeriodPct = false,
}: {
  rank: number;
  item: TrCompanySummary;
  variant: "win" | "loss";
  pnlValue: string;
  usePeriodPct?: boolean;
}) {
  const base = useAppBasePath();
  const isWin = variant === "win";
  const gainPct = usePeriodPct ? item.realized_pnl_after_tax_gain_pct : item.total_return_gain_pct;
  const lossPct = usePeriodPct ? item.realized_pnl_after_tax_loss_pct : item.total_return_loss_pct;

  return (
    <li>
      <Link
        href={`${base}/tr/companies/${encodeURIComponent(item.symbol)}`}
        className="flex items-center gap-3 rounded-xl px-3 py-2.5 hover:bg-gray-50 transition-colors group"
      >
        <span
          className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
            isWin ? "bg-green-50 text-green-700" : "bg-red-50 text-red-700"
          }`}
        >
          {rank}
        </span>
        <div className="min-w-0 flex-1">
          <p
            className="text-sm font-medium text-gray-900 truncate group-hover:text-primary-600"
            title={item.name}
          >
            {item.name}
          </p>
          <p className="text-[11px] text-gray-400 font-mono truncate mt-0.5" title={item.symbol}>
            {item.symbol}
          </p>
        </div>
        <div className="shrink-0 text-right whitespace-nowrap pl-2">
          <PnlCell value={pnlValue} />
          <p className="text-[11px] mt-0.5">
            <UnifiedPctCell gainPct={gainPct} lossPct={lossPct} />
          </p>
        </div>
      </Link>
    </li>
  );
}

function PnlRankPanel({
  title,
  icon: Icon,
  items,
  variant,
  emptyText,
  pnlKey,
}: {
  title: string;
  icon: typeof TrendingUp;
  items: TrCompanySummary[];
  variant: "win" | "loss";
  emptyText: string;
  pnlKey: "total_pnl" | "realized_pnl_after_tax";
}) {
  const accent = variant === "win" ? "text-green-700" : "text-red-700";

  return (
    <section className="bg-white rounded-2xl border border-gray-100 overflow-hidden">
      <div className={`px-5 py-4 border-b border-gray-100 flex items-center gap-2 ${accent}`}>
        <Icon className="w-4 h-4 shrink-0" />
        <h3 className="font-semibold">{title}</h3>
        <span className="ml-auto text-xs text-gray-400 font-normal">{items.length} 个</span>
      </div>
      {items.length === 0 ? (
        <p className="px-5 py-10 text-sm text-gray-400 text-center">{emptyText}</p>
      ) : (
        <ul className="p-2">
          {items.map((item, index) => (
            <PnlRankItem
              key={item.symbol}
              rank={index + 1}
              item={item}
              variant={variant}
              pnlValue={item[pnlKey]}
              usePeriodPct={pnlKey === "realized_pnl_after_tax"}
            />
          ))}
        </ul>
      )}
    </section>
  );
}

export default function TrOverviewPage() {
  const base = useAppBasePath();
  const { startDate, endDate, isFiltered } = useTrDateRangeContext();
  const queryClient = useQueryClient();
  const {
    data,
    isLoading,
    isFetching: isValidating,
    error,
    refetch: refresh,
  } = useTrOverviewQuery(startDate || undefined, endDate || undefined);
  const [syncing, setSyncing] = useState(false);

  const loadLive = useCallback(async () => {
    setSyncing(true);
    try {
      const fresh = await fetchTrPortfolioOverview(
        true,
        startDate || undefined,
        endDate || undefined
      );
      queryClient.setQueryData(trKeys.overview(startDate || undefined, endDate || undefined), fresh);
    } catch (e) {
      alert(e instanceof Error ? e.message : "同步失败");
    } finally {
      setSyncing(false);
    }
  }, [startDate, endDate, queryClient]);

  const classChart = useMemo(() => {
    if (!data) return [];
    return data.current.asset_class_allocation.map((a) => ({
      name: a.label || "未知",
      value: parseFloat(a.value),
      weight: parseFloat(a.weight_pct),
    }));
  }, [data]);

  const monthlyChart = useMemo(() => {
    if (!data) return [];
    return data.period.monthly_pnl.map((m) => ({
      month: m.month,
      pnl: parseFloat(m.pnl_after_tax),
    }));
  }, [data]);

  if (isLoading && !data) {
    return (
      <div className="min-h-[50vh] flex flex-col items-center justify-center gap-2">
        <RefreshCw className="w-8 h-8 animate-spin text-gray-400" />
        <p className="text-sm text-gray-500">加载中…</p>
      </div>
    );
  }

  const errorMessage = error instanceof Error ? error.message : null;
  if (errorMessage && !data) {
    const isNetwork =
      errorMessage === "Failed to fetch" ||
      errorMessage.includes("NetworkError") ||
      errorMessage.includes("network");
    return (
      <div className="min-h-[50vh] flex flex-col items-center justify-center gap-3 px-4 text-center">
        <p className="text-gray-700 font-medium">无法加载 TR 投资数据</p>
        <p className="text-sm text-gray-500 max-w-md">{errorMessage}</p>
        <p className="text-sm text-gray-500 max-w-md">
          {isNetwork
            ? "请求超时或后端未响应。若其他 TR 页面正常，请稍后重试；仍失败请重启后端容器。"
            : "若尚未配置 TR，请先在"}{" "}
          {!isNetwork && (
            <>
              <Link href={`${base}/settings`} className="text-primary-600 hover:underline">
                集成设置
              </Link>{" "}
              配置 TR 手机号与 PIN，连接后点击顶栏「同步」。
            </>
          )}
        </p>
        <button
          type="button"
          onClick={() => void refresh()}
          className="mt-2 px-4 py-2 border border-gray-200 rounded-lg text-sm bg-white hover:bg-gray-50"
        >
          重试（使用已同步数据）
        </button>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="min-h-[50vh] flex flex-col items-center justify-center gap-3 px-4 text-center text-gray-500">
        <p>暂无 TR 数据</p>
        <p className="text-sm">
          请连接 Trade Republic 并同步持仓，然后在「管理 Trade Republic」中导入官方 Transaction export.csv。
        </p>
      </div>
    );
  }

  const { period, current } = data;
  const periodSummary = period.summary;
  const currentSummary = current.summary;
  const liquidation = current.liquidation;
  const periodLabel = period.filtered && period.start && period.end
    ? `${period.start} 至 ${period.end}`
    : "全部历史";

  const hasTransactions = periodSummary.transaction_count > 0;
  const hasHoldings = currentSummary.held_count > 0 || current.positions.length > 0;
  const winnerPnlKey = period.filtered ? "realized_pnl_after_tax" as const : "total_pnl" as const;

  return (
    <main className="max-w-6xl mx-auto px-4 sm:px-6 py-8 space-y-8">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">TR 投资总览</h1>
          <p className="text-sm text-gray-500 mt-0.5">
            持仓与市值来自 TR API 实时同步
            {data.last_sync_at && (
              <> · 上次同步 {formatDate(data.last_sync_at)}</>
            )}
            {isFiltered && startDate && endDate && (
              <> · 统计 {startDate} 至 {endDate}</>
            )}
          </p>
          <p className="text-xs text-gray-400 mt-1">
            {hasTransactions
              ? `已同步 ${periodSummary.transaction_count} 条交易历史（API 自动导入）`
              : hasHoldings
                ? "持仓已同步；点击顶栏「同步」可导入完整交易历史（首次可能需数十秒）"
                : "连接 TR 并同步后，持仓与交易历史均通过 API 自动获取"}
          </p>
          <p className="text-xs text-gray-400 mt-1">
            下方分为「时段统计」与「当前快照」：筛选时间段只影响交易与盈亏记录，持仓市值始终为 API 实时数据。
          </p>
          {isValidating && data && (
            <p className="text-xs text-primary-500 mt-1 flex items-center gap-1">
              <RefreshCw className="w-3 h-3 animate-spin" />
              正在更新数据…
            </p>
          )}
        </div>
        <button
          type="button"
          onClick={() => void loadLive()}
          disabled={isValidating || syncing}
          className="flex items-center gap-2 px-4 py-2 border border-gray-200 rounded-lg text-sm bg-white hover:bg-gray-50 disabled:opacity-50"
        >
          <RefreshCw className={`w-4 h-4 ${isValidating || syncing ? "animate-spin" : ""}`} />
          {syncing ? "同步中…" : "刷新"}
        </button>
      </div>
      {/* —— 时段统计 —— */}
      <section className="space-y-6 rounded-2xl border border-blue-100 bg-blue-50/20 p-5 sm:p-6">
        <SectionHeader
          title="时段统计"
          subtitle="交易、已实现盈亏、现金流与月度表现（随时间段筛选变化）"
          badge={periodLabel}
          badgeTone="blue"
        />

        <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-3">
          <StatCard label="交易笔数" value={String(periodSummary.transaction_count)} />
          <StatCard label="涉及标的" value={String(periodSummary.traded_count)} />
          <StatCard
            label="已实现（税后）"
            value={formatCurrency(periodSummary.realized_pnl_after_tax, "EUR")}
            sub={period.filtered ? "股票买卖（含预扣税/退税）" : undefined}
            positive={parseFloat(periodSummary.realized_pnl_after_tax) >= 0}
          />
          <StatCard
            label="时段净盈亏"
            value={formatCurrency(periodSummary.period_net_pnl, "EUR")}
            sub={
              period.filtered
                ? "买卖 + 分红 + 利息 + 账户退税"
                : "含卖出、分红、利息、退税"
            }
            positive={parseFloat(periodSummary.period_net_pnl) >= 0}
          />
          <StatCard
            label="净投入"
            value={formatCurrency(period.cash_flow.net_funding, "EUR")}
            sub={period.cash_flow.roi_pct != null ? `ROI ${formatPct(period.cash_flow.roi_pct)}` : undefined}
          />
          <StatCard
            label="买卖次数"
            value={`${periodSummary.buy_count} / ${periodSummary.sell_count}`}
            sub="买 / 卖"
          />
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="bg-white rounded-2xl border border-gray-100 p-5 space-y-2">
            <h3 className="font-semibold text-gray-900">时段收入</h3>
            <p className="text-sm text-gray-600">
              分红（毛/净）：{formatCurrency(period.income_costs.total_dividends_gross, "EUR")} /{" "}
              {formatCurrency(period.income_costs.total_dividends_net, "EUR")}
            </p>
            <p className="text-sm text-gray-600">
              利息（毛/净）：{formatCurrency(period.income_costs.total_interest_gross, "EUR")} /{" "}
              {formatCurrency(period.income_costs.total_interest_net, "EUR")}
            </p>
          </div>
          <div className="bg-white rounded-2xl border border-gray-100 p-5 space-y-2">
            <h3 className="font-semibold text-gray-900">时段成本</h3>
            <p className="text-sm text-gray-600">
              交易手续费：{formatCurrency(period.income_costs.total_fees, "EUR")}
            </p>
            <p className="text-sm text-gray-600">
              买入投入：{formatCurrency(periodSummary.total_invested, "EUR")}
            </p>
            <p className="text-sm text-gray-600">
              卖出回款：{formatCurrency(periodSummary.total_proceeds, "EUR")}
            </p>
          </div>
          <div className="bg-white rounded-2xl border border-gray-100 p-5 space-y-2">
            <h3 className="font-semibold text-gray-900">时段税务</h3>
            <p className="text-sm text-gray-600">
              已预扣税：{formatCurrency(period.tax_summary.total_taxes_withheld, "EUR")}
            </p>
            <p className="text-sm text-gray-600">
              退税：{formatCurrency(period.tax_summary.total_tax_refunds, "EUR")}
            </p>
            <p className="text-sm text-gray-600">
              净税负：{formatCurrency(period.tax_summary.net_tax_paid, "EUR")}
            </p>
            {period.tax_summary.effective_tax_rate_pct && (
              <p className="text-sm text-gray-600">
                有效税率：{formatPct(period.tax_summary.effective_tax_rate_pct)}
              </p>
            )}
          </div>
        </div>

        <div className="bg-white rounded-2xl border border-gray-100 p-5">
          <h3 className="font-semibold text-gray-900 mb-4">
            {period.filtered ? "月度股票买卖盈亏（税后）" : "月度盈亏（税后）"}
          </h3>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={monthlyChart}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
              <XAxis dataKey="month" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip formatter={(v: number) => formatCurrency(v, "EUR")} />
              <Bar dataKey="pnl" fill="#6366f1" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <PnlRankPanel
            title={period.filtered ? "时段赢家 Top 5" : "赢家 Top 5"}
            icon={TrendingUp}
            items={period.winners}
            variant="win"
            emptyText="暂无盈利标的"
            pnlKey={winnerPnlKey}
          />
          <PnlRankPanel
            title={period.filtered ? "时段输家 Top 5" : "输家 Top 5"}
            icon={TrendingDown}
            items={period.losers}
            variant="loss"
            emptyText="暂无亏损标的"
            pnlKey={winnerPnlKey}
          />
        </div>
      </section>

      {/* —— 当前快照 —— */}
      <section className="space-y-6 rounded-2xl border border-emerald-100 bg-emerald-50/20 p-5 sm:p-6">
        <SectionHeader
          title="当前快照"
          subtitle="持仓、市值与清仓测算（TR API 实时同步，不受时间段筛选影响）"
          badge={
            current.snapshot_at
              ? `同步于 ${formatDate(current.snapshot_at)}`
              : "实时"
          }
          badgeTone="emerald"
        />

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div className="sm:col-span-3 rounded-2xl border border-emerald-200 bg-white p-5 shadow-sm">
            <p className="text-xs font-medium text-emerald-700 mb-1">预计总盈利</p>
            <p
              className={`text-3xl font-bold tabular-nums ${
                parseFloat(currentSummary.expected_total_pnl) >= 0 ? "text-green-600" : "text-red-600"
              }`}
            >
              {parseFloat(currentSummary.expected_total_pnl) >= 0 ? "+" : ""}
              {formatCurrency(currentSummary.expected_total_pnl, "EUR")}
            </p>
            <p className="text-xs text-gray-500 mt-2">
              已实现 {formatCurrency(currentSummary.realized_pnl, "EUR")}（税前）
              {" + "}
              浮盈/浮亏 {formatCurrency(currentSummary.unrealized_pnl, "EUR")}
              {currentSummary.expected_total_pnl_pct
                ? ` · 相对累计投入 ${formatPct(currentSummary.expected_total_pnl_pct)}`
                : ""}
            </p>
            <p className="text-xs text-gray-400 mt-1">
              对齐 TR App「Max」口径：历史已实现 + 当前未实现；税后已实现合计{" "}
              {formatCurrency(currentSummary.expected_total_pnl_after_tax, "EUR")}
            </p>
          </div>
        </div>

        <section className="bg-gradient-to-br from-gray-900 to-gray-800 rounded-2xl p-6 text-white">
          <div className="flex items-start gap-3 mb-4">
            <Wallet className="w-6 h-6 mt-0.5 opacity-80" />
            <div>
              <h2 className="text-lg font-semibold">全部卖掉能剩多少（税后估算）</h2>
              <p className="text-sm text-gray-300 mt-1">{liquidation.note}</p>
            </div>
          </div>
          <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
            <div>
              <p className="text-xs text-gray-400">持仓市值</p>
              <p className="text-2xl font-bold">{formatCurrency(liquidation.positions_gross, "EUR")}</p>
            </div>
            <div>
              <p className="text-xs text-gray-400">账户现金</p>
              <p className="text-2xl font-bold">{formatCurrency(liquidation.cash_balance, "EUR")}</p>
            </div>
            <div>
              <p className="text-xs text-gray-400">预估预扣税 + 卖单手续费</p>
              <p className="text-2xl font-bold text-red-300">
                −{formatCurrency(
                  parseFloat(liquidation.total_estimated_tax) + parseFloat(liquidation.estimated_sell_fees),
                  "EUR"
                )}
              </p>
            </div>
          </div>

          <div className="mt-5 pt-5 border-t border-white/10 grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="rounded-xl bg-white/5 px-4 py-3">
              <p className="text-xs text-gray-400">目前总资本</p>
              <p className="text-3xl font-bold mt-1">
                {formatCurrency(liquidation.total_gross, "EUR")}
              </p>
              <p className="text-xs text-gray-500 mt-1">持仓市值 + 账户现金</p>
            </div>
            <div className="rounded-xl bg-white/5 px-4 py-3">
              <p className="text-xs text-gray-400">清仓后净到手</p>
              <p className="text-3xl font-bold text-green-300 mt-1">
                {formatCurrency(liquidation.net_after_liquidation, "EUR")}
              </p>
              <p className="text-xs text-gray-500 mt-1">扣除预估税与卖单手续费后</p>
            </div>
          </div>
          <div className="mt-4 grid grid-cols-2 md:grid-cols-3 gap-3 text-sm text-gray-300">
            <span>资本利得税（估）：{formatCurrency(liquidation.estimated_capital_gains_tax, "EUR")}</span>
            <span>团结税（估）：{formatCurrency(liquidation.estimated_solidarity_tax, "EUR")}</span>
            <span>待预扣税（未实现）：{formatCurrency(liquidation.total_estimated_tax, "EUR")}</span>
          </div>
        </section>

        <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-3">
          <StatCard label="持仓数" value={String(currentSummary.held_count)} />
          <StatCard label="组合总值" value={formatCurrency(currentSummary.total_portfolio_value, "EUR")} />
          <StatCard label="持仓市值" value={formatCurrency(currentSummary.total_market_value, "EUR")} />
          <StatCard
            label="已实现（税前）"
            value={formatCurrency(currentSummary.realized_pnl, "EUR")}
            positive={parseFloat(currentSummary.realized_pnl) >= 0}
          />
          <StatCard
            label="浮盈/浮亏"
            value={formatCurrency(currentSummary.unrealized_pnl, "EUR")}
            sub={
              parseFloat(currentSummary.unrealized_pnl) >= 0
                ? currentSummary.unrealized_gain_pct
                  ? `浮盈 ${formatPct(currentSummary.unrealized_gain_pct)}`
                  : undefined
                : currentSummary.unrealized_loss_pct
                  ? `浮亏 ${formatPct(currentSummary.unrealized_loss_pct)}`
                  : undefined
            }
            positive={parseFloat(currentSummary.unrealized_pnl) >= 0}
          />
          <StatCard
            label="预计总盈利"
            value={formatCurrency(currentSummary.expected_total_pnl, "EUR")}
            sub={
              currentSummary.expected_total_pnl_pct
                ? formatPct(currentSummary.expected_total_pnl_pct)
                : "已实现 + 浮盈/浮亏"
            }
            positive={parseFloat(currentSummary.expected_total_pnl) >= 0}
          />
          <StatCard
            label="预计总盈利（税后已实现）"
            value={formatCurrency(currentSummary.expected_total_pnl_after_tax, "EUR")}
            sub="已实现税后 + 浮盈/浮亏"
            positive={parseFloat(currentSummary.expected_total_pnl_after_tax) >= 0}
          />
          <StatCard
            label="清仓后总盈亏（估）"
            value={formatCurrency(currentSummary.total_pnl_after_tax_estimate, "EUR")}
            sub="含未实现预扣税估算"
            positive={parseFloat(currentSummary.total_pnl_after_tax_estimate) >= 0}
          />
          <StatCard
            label="预计税后盈利"
            value={
              currentSummary.net_profit_after_tax_pct
                ? formatPct(currentSummary.net_profit_after_tax_pct)
                : "—"
            }
            sub="全部卖掉后相对成本的收益率"
            positive={
              currentSummary.net_profit_after_tax_pct
                ? parseFloat(currentSummary.net_profit_after_tax_pct) >= 0
                : undefined
            }
          />
          <StatCard label="集中度 HHI" value={formatNumber(currentSummary.concentration_hhi)} sub="越高越集中" />
        </div>

        <div className="bg-white rounded-2xl border border-gray-100 p-5">
          <h3 className="font-semibold text-gray-900 mb-4">资产类别配置（当前）</h3>
          <ResponsiveContainer width="100%" height={240}>
            <PieChart>
              <Pie data={classChart} dataKey="value" nameKey="name" cx="50%" cy="50%" innerRadius={50} outerRadius={80}>
                {classChart.map((entry) => (
                  <Cell key={entry.name} fill={CLASS_COLORS[entry.name] || "#94a3b8"} />
                ))}
              </Pie>
              <Tooltip formatter={(v: number) => formatCurrency(v, "EUR")} />
            </PieChart>
          </ResponsiveContainer>
          <div className="flex flex-wrap gap-3 mt-2">
            {classChart.map((a) => (
              <span key={a.name} className="text-xs text-gray-600">
                {a.name} {formatWeight(a.weight)}
              </span>
            ))}
          </div>
        </div>

        <section className="bg-white rounded-2xl border border-gray-100 overflow-hidden">
          <div className="p-5 border-b border-gray-100 flex items-center justify-between gap-4">
            <div>
              <h3 className="font-semibold text-gray-900">当前持仓</h3>
              <p className="text-xs text-gray-500 mt-1">浮盈/浮亏与清仓税后测算 · 实时 API</p>
            </div>
            <span className="text-xs text-gray-400 shrink-0">{current.positions.length} 个标的</span>
          </div>

          <div className="md:hidden p-4 space-y-3">
            {current.positions.map((p) => (
              <HoldingCard key={p.symbol} position={p} />
            ))}
          </div>

          <div className="hidden md:block overflow-x-auto">
            <table className="w-full text-sm min-w-[960px]">
              <thead>
                <tr className="border-b border-gray-100 bg-gray-50/80">
                  <Th className="sticky left-0 z-10 bg-gray-50/95 backdrop-blur-sm min-w-[200px]">标的</Th>
                  <Th align="right" className="bg-blue-50/40">数量</Th>
                  <Th align="right" className="bg-blue-50/40">市值</Th>
                  <Th align="right" className="bg-blue-50/40">成本</Th>
                  <Th align="right" className="bg-emerald-50/40" title="未实现盈亏">浮盈亏</Th>
                  <Th align="right" className="bg-emerald-50/40" title="相对持仓成本的浮盈/浮亏比例">浮盈%</Th>
                  <Th align="right" className="bg-emerald-50/40" title="相对累计投入的总盈亏比例（含已实现）">总盈亏%</Th>
                  <Th align="right" className="bg-emerald-50/40" title="相对累计投入的税后总盈亏比例">税后%</Th>
                  <Th align="right" className="bg-amber-50/40" title="预估资本利得税 + 团结税">预扣税</Th>
                  <Th align="right" className="bg-amber-50/40" title="卖出并扣税后净到手">净到手</Th>
                  <Th align="right" className="bg-gray-50/40">占比</Th>
                </tr>
              </thead>
              <tbody>
                {current.positions.map((p) => (
                  <tr key={p.symbol} className="group border-t border-gray-50 hover:bg-gray-50/60">
                    <td className="py-3 px-3 sticky left-0 z-10 bg-white group-hover:bg-gray-50/60">
                      <HoldingNameCell name={p.name} symbol={p.symbol} assetClass={p.asset_class} />
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums whitespace-nowrap text-gray-700">
                      {formatQuantity(p.quantity_held)}
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums whitespace-nowrap font-medium">
                      {formatCurrency(p.market_value || "0", "EUR")}
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums whitespace-nowrap text-gray-600">
                      {formatCurrency(p.cost_basis, "EUR")}
                    </td>
                    <td className="py-3 px-3 text-right whitespace-nowrap">
                      <PnlCell value={p.unrealized_pnl} />
                    </td>
                    <td className="py-3 px-3 text-right whitespace-nowrap">
                      <UnifiedPctCell gainPct={p.unrealized_gain_pct} lossPct={p.unrealized_loss_pct} />
                    </td>
                    <td className="py-3 px-3 text-right whitespace-nowrap">
                      <UnifiedPctCell
                        gainPct={p.total_return_gain_pct}
                        lossPct={p.total_return_loss_pct}
                      />
                    </td>
                    <td className="py-3 px-3 text-right whitespace-nowrap">
                      <PctCell
                        value={
                          pickGainLossPct(
                            p.total_return_after_tax_gain_pct,
                            p.total_return_after_tax_loss_pct
                          ) ?? p.net_profit_after_tax_pct
                        }
                      />
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums whitespace-nowrap text-red-600">
                      −{formatCurrency(p.liquidation_estimated_tax, "EUR")}
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums whitespace-nowrap font-semibold text-gray-900">
                      {formatCurrency(p.liquidation_net_proceeds, "EUR")}
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums whitespace-nowrap text-gray-500">
                      {formatWeight(parseFloat(p.weight_pct))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </section>

        <div className="flex gap-3 pb-8">
          <Link href={`${base}/tr/companies`} className="text-sm text-primary-600 hover:underline">
            查看全部历史投资回顾 →
          </Link>
        </div>
    </main>
  );
}
