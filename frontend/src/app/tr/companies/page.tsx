"use client";

import {
  formatCurrency,
  formatDate,
  formatPct,
  formatQuantity,
  isTrPositionClosed,
  pickGainLossPct,
  pickTotalReturnAfterTaxPct,
  pickTotalReturnPct,
} from "@/lib/api";
import { useTrDateRangeContext } from "@/contexts/TrDateRangeContext";
import { useAppBasePath } from "@/hooks/useAppBasePath";
import type { TrTimingReviewEntry } from "@/lib/types";
import {
  ChevronRight,
  RefreshCw,
  Target,
  TrendingDown,
  TrendingUp,
  Zap,
} from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { useTrCompaniesQuery, useTrTimingQuery } from "@/hooks/useTrQueries";

function PnlBadge({ value, currency }: { value: string; currency: string }) {
  const num = parseFloat(value);
  const positive = num >= 0;
  return (
    <span
      className={`inline-flex items-center gap-1 font-semibold ${
        positive ? "text-green-600" : "text-red-600"
      }`}
    >
      {positive ? <TrendingUp className="w-3.5 h-3.5" /> : <TrendingDown className="w-3.5 h-3.5" />}
      {formatCurrency(Math.abs(num), currency)}
    </span>
  );
}

function TimingRankList({
  title,
  subtitle,
  icon: Icon,
  tone,
  items,
  base,
}: {
  title: string;
  subtitle: string;
  icon: typeof Zap;
  tone: "regret" | "great";
  items: TrTimingReviewEntry[];
  base: string;
}) {
  if (items.length === 0) {
    return (
      <div className="bg-white rounded-2xl border border-gray-100 p-5">
        <div className="flex items-center gap-2 mb-1">
          <Icon className={`w-4 h-4 ${tone === "regret" ? "text-orange-500" : "text-emerald-600"}`} />
          <h2 className="font-semibold text-gray-900">{title}</h2>
        </div>
        <p className="text-xs text-gray-500 mb-3">{subtitle}</p>
        <p className="text-sm text-gray-400 py-6 text-center">暂无符合条件的记录</p>
      </div>
    );
  }

  return (
    <div className="bg-white rounded-2xl border border-gray-100 overflow-hidden">
      <div className="px-5 py-4 border-b border-gray-50">
        <div className="flex items-center gap-2">
          <Icon className={`w-4 h-4 ${tone === "regret" ? "text-orange-500" : "text-emerald-600"}`} />
          <h2 className="font-semibold text-gray-900">{title}</h2>
        </div>
        <p className="text-xs text-gray-500 mt-1">{subtitle}</p>
      </div>
      <ol className="divide-y divide-gray-50">
        {items.map((item, idx) => (
          <li key={item.symbol}>
            <Link
              href={`${base}/tr/companies/${encodeURIComponent(item.symbol)}`}
              className="flex items-center gap-3 px-5 py-3.5 hover:bg-gray-50 transition-colors"
            >
              <span
                className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
                  tone === "regret" ? "bg-orange-50 text-orange-700" : "bg-emerald-50 text-emerald-700"
                }`}
              >
                {idx + 1}
              </span>
              <div className="min-w-0 flex-1">
                <p className="font-medium text-gray-900 truncate">{item.name}</p>
                <p className="text-xs text-gray-500 mt-0.5">
                  {item.ticker ? (
                    <span className="font-mono text-gray-600">{item.ticker}</span>
                  ) : null}
                  {item.ticker ? " · " : ""}
                  {formatDate(item.sell_at)} 卖出 · 卖价 {formatCurrency(item.sell_price, item.currency)}
                  {" · "}
                  现价 {formatCurrency(item.current_price, item.currency)}
                </p>
                <p className="text-xs text-gray-400 mt-0.5">
                  该笔卖出盈亏 {formatCurrency(item.sell_pnl, item.currency)}
                </p>
              </div>
              <div className="text-right shrink-0">
                <p
                  className={`text-sm font-bold tabular-nums ${
                    tone === "regret" ? "text-orange-600" : "text-emerald-600"
                  }`}
                >
                  {formatPct(item.gap_pct)}
                </p>
                <p className="text-[11px] text-gray-400 mt-0.5">
                  {tone === "regret" ? "少赚幅度" : "逃顶幅度"}
                </p>
              </div>
              <ChevronRight className="w-4 h-4 text-gray-300 shrink-0" />
            </Link>
          </li>
        ))}
      </ol>
    </div>
  );
}

export default function TrCompaniesPage() {
  const base = useAppBasePath();
  const { startDate, endDate, isFiltered } = useTrDateRangeContext();
  const {
    data: companies,
    isLoading: companiesLoading,
    isFetching: companiesValidating,
    refetch: refreshCompanies,
  } = useTrCompaniesQuery(startDate || undefined, endDate || undefined);
  const {
    data: timing,
    isFetching: timingValidating,
    refetch: refreshTiming,
  } = useTrTimingQuery(5);
  const isValidating = companiesValidating || timingValidating;
  const [query, setQuery] = useState("");

  const refresh = async () => {
    await Promise.all([refreshCompanies(), refreshTiming()]);
  };

  const companyRows = companies ?? [];
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return companyRows;
    return companyRows.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        c.symbol.toLowerCase().includes(q) ||
        (c.ticker || "").toLowerCase().includes(q)
    );
  }, [companyRows, query]);

  const totals = useMemo(() => {
    return companyRows.reduce(
      (acc, c) => {
        acc.realized += parseFloat(c.realized_pnl);
        acc.unrealized += parseFloat(c.unrealized_pnl);
        acc.total += parseFloat(c.total_pnl);
        return acc;
      },
      { realized: 0, unrealized: 0, total: 0 }
    );
  }, [companyRows]);

  return (
    <main className="max-w-5xl mx-auto px-4 sm:px-6 py-8 space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">历史投资回顾</h1>
          <p className="text-sm text-gray-500 mt-0.5">
            {isFiltered && startDate && endDate
              ? `${startDate} 至 ${endDate} · 卖飞/逃顶榜为全历史对比现价`
              : "全部交易过的标的 · 含卖飞榜与逃顶榜"}
          </p>
          {isValidating && companies && (
            <p className="text-xs text-primary-500 mt-1 flex items-center gap-1">
              <RefreshCw className="w-3 h-3 animate-spin" />
              正在更新数据…
            </p>
          )}
        </div>
        <button
          type="button"
          onClick={() => void refresh()}
          disabled={isValidating}
          className="p-2 border border-gray-200 rounded-lg bg-white hover:bg-gray-50 disabled:opacity-50"
        >
          <RefreshCw className={`w-4 h-4 ${isValidating ? "animate-spin" : ""}`} />
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <TimingRankList
          title="卖飞榜"
          subtitle="亏损卖出后股价反弹 — 正股 Top 5，按「现价 vs 卖价」涨幅排序（拍大腿指数）"
          icon={Zap}
          tone="regret"
          items={timing?.sell_too_early ?? []}
          base={base}
        />
        <TimingRankList
          title="逃顶榜"
          subtitle="盈利卖出后股价回落 — 正股 Top 5，按「卖价 vs 现价」跌幅排序（高抛得分）"
          icon={Target}
          tone="great"
          items={timing?.sell_well_timed ?? []}
          base={base}
        />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="bg-white rounded-xl border border-gray-100 p-4">
          <p className="text-xs text-gray-500">已实现盈亏</p>
          <p className="text-lg font-bold mt-1">
            <PnlBadge value={String(totals.realized)} currency="EUR" />
          </p>
        </div>
        <div className="bg-white rounded-xl border border-gray-100 p-4">
          <p className="text-xs text-gray-500">未实现盈亏</p>
          <p className="text-lg font-bold mt-1">
            <PnlBadge value={String(totals.unrealized)} currency="EUR" />
          </p>
        </div>
        <div className="bg-white rounded-xl border border-gray-100 p-4">
          <p className="text-xs text-gray-500">总盈亏</p>
          <p className="text-lg font-bold mt-1">
            <PnlBadge value={String(totals.total)} currency="EUR" />
          </p>
        </div>
      </div>

      <div className="bg-white rounded-2xl border border-gray-100 p-4">
        <input
          type="search"
          placeholder="搜索公司名或 Ticker（如 ORCL）..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm"
        />
      </div>

      {companiesLoading && !companies ? (
        <p className="text-center text-gray-400 py-12">加载中...</p>
      ) : filtered.length === 0 ? (
        <p className="text-center text-gray-400 py-12">
          暂无 TR 数据。请同步持仓并在「管理 Trade Republic → 官方 CSV」导入 Transaction export.csv。
        </p>
      ) : (
        <div className="bg-white rounded-2xl border border-gray-100 divide-y divide-gray-50">
          {filtered.map((company) => (
            <Link
              key={company.symbol}
              href={`${base}/tr/companies/${encodeURIComponent(company.symbol)}`}
              className="flex items-center justify-between gap-4 px-5 py-4 hover:bg-gray-50 transition-colors"
            >
              <div className="min-w-0">
                <p className="font-medium text-gray-900 truncate">{company.name}</p>
                <p className="text-xs text-gray-400 mt-0.5">
                  {company.ticker ? (
                    <span className="font-mono text-gray-600">{company.ticker}</span>
                  ) : (
                    <span className="font-mono">{company.symbol}</span>
                  )}
                </p>
                <p className="text-xs text-gray-500 mt-1">
                  {company.transaction_count} 笔交易
                  {isTrPositionClosed(company.quantity_held) ? (
                    <span className="text-gray-400 ml-1">· 已清仓</span>
                  ) : (
                    ` · 持仓 ${formatQuantity(company.quantity_held)}`
                  )}
                  {(() => {
                    const totalPct = pickTotalReturnPct(company);
                    const afterTaxPct = pickTotalReturnAfterTaxPct(company);
                    if (!totalPct && !afterTaxPct) return null;
                    const isGain = totalPct
                      ? parseFloat(totalPct) >= 0
                      : afterTaxPct
                        ? parseFloat(afterTaxPct) >= 0
                        : true;
                    return (
                      <>
                        {totalPct && (
                          <span
                            className={`ml-1 ${isGain ? "text-green-600" : "text-red-600"}`}
                          >
                            · 总{isGain ? "盈利" : "亏损"} {formatPct(totalPct)}
                          </span>
                        )}
                        {afterTaxPct && (
                          <span className="text-gray-500 ml-1">
                            · 税后 {formatPct(afterTaxPct)}
                          </span>
                        )}
                      </>
                    );
                  })()}
                  {!isTrPositionClosed(company.quantity_held) && (
                    <>
                      {company.unrealized_gain_pct && (
                        <span className="text-green-600 ml-1">
                          · 浮盈 {formatPct(company.unrealized_gain_pct)}
                        </span>
                      )}
                      {company.unrealized_loss_pct && (
                        <span className="text-red-600 ml-1">
                          · 浮亏 {formatPct(pickGainLossPct(null, company.unrealized_loss_pct))}
                        </span>
                      )}
                    </>
                  )}
                </p>
              </div>
              <div className="flex flex-col items-end gap-1 shrink-0">
                {(() => {
                  const totalPct = pickTotalReturnPct(company);
                  if (!totalPct) return null;
                  const isGain = parseFloat(totalPct) >= 0;
                  return (
                    <span
                      className={`text-xs font-semibold tabular-nums ${
                        isGain ? "text-green-600" : "text-red-600"
                      }`}
                    >
                      {formatPct(totalPct)}
                    </span>
                  );
                })()}
                <div className="flex items-center gap-3">
                  <PnlBadge value={company.total_pnl} currency={company.currency} />
                  <ChevronRight className="w-4 h-4 text-gray-300" />
                </div>
              </div>
            </Link>
          ))}
        </div>
      )}
    </main>
  );
}
