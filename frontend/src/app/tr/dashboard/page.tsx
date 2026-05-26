"use client";

import {
  TrChartRangeTabs,
  TrPriceChartView,
  useTrInstrumentChart,
} from "@/components/tr/TrPriceChart";
import {
  addTrWatchlistItem,
  fetchMarketSearch,
  formatCurrency,
  formatDate,
  formatNumber,
  formatPct,
  formatQuantity,
  removeTrWatchlistItem,
} from "@/lib/api";
import type {
  MarketSearchResult,
  TrChartRange,
  TrDashboardInstrument,
} from "@/lib/types";
import { BarChart2, Eye, EyeOff, Plus, RefreshCw, Trash2, TrendingDown, TrendingUp } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useAppBasePath } from "@/hooks/useAppBasePath";
import { useTrDashboardQuery, trKeys } from "@/hooks/useTrQueries";
import { useQueryClient } from "@tanstack/react-query";

const CHARTS_STORAGE_KEY = "tr_dashboard_show_charts";

function loadShowCharts(): boolean {
  if (typeof window === "undefined") return true;
  const v = localStorage.getItem(CHARTS_STORAGE_KEY);
  return v !== "false";
}

function InstrumentCard({
  item,
  showChart,
  chartRange,
  onRemove,
}: {
  item: TrDashboardInstrument;
  showChart: boolean;
  chartRange: TrChartRange;
  onRemove?: () => void;
}) {
  const base = useAppBasePath();
  const isHolding = item.source === "holding";
  const { chart, loading: chartLoading } = useTrInstrumentChart(
    item.symbol,
    chartRange,
    item.name,
    showChart
  );

  const priceStr = isHolding
    ? item.current_price
    : chart?.current_price ?? item.current_price;
  const price = priceStr ? parseFloat(priceStr) : null;
  const changePctStr = isHolding
    ? item.change_pct
    : chart?.change_pct ?? item.change_pct;
  const changePct = changePctStr ? parseFloat(changePctStr) : null;
  const changeAmountStr = isHolding
    ? item.change_amount
    : chart?.change_amount ?? item.change_amount;
  const positive = changePct !== null ? changePct >= 0 : price !== null;
  const linkToCompany =
    item.source === "holding" && (item.symbol_kind === "isin" || item.symbol_kind == null);

  return (
    <div className="bg-white rounded-2xl border border-gray-100 shadow-sm overflow-hidden">
      <div className="p-4 border-b border-gray-50 flex items-start justify-between gap-3">
        <div className="min-w-0">
          {linkToCompany ? (
            <Link
              href={`${base}/tr/companies/${encodeURIComponent(item.symbol)}`}
              className="font-semibold text-gray-900 hover:text-primary-600 truncate block"
            >
              {item.name}
            </Link>
          ) : (
            <p className="font-semibold text-gray-900 truncate">{item.name}</p>
          )}
          <p className="text-xs text-gray-400 font-mono mt-0.5">{item.symbol}</p>
          {item.source === "holding" && item.quantity && (
            <p className="text-xs text-gray-500 mt-1">
              持仓 {formatQuantity(item.quantity)}
              {item.avg_cost ? ` · 成本 ${formatCurrency(item.avg_cost, "EUR")}` : ""}
            </p>
          )}
          {(chart?.pe_ratio || chart?.forward_pe) && (
            <p className="text-xs text-gray-500 mt-1">
              {chart.pe_ratio ? `PE ${formatNumber(chart.pe_ratio)}` : ""}
              {chart.forward_pe ? ` · 动态 PE ${formatNumber(chart.forward_pe)}` : ""}
            </p>
          )}
        </div>
        <div className="text-right shrink-0">
          {price !== null ? (
            <p className="text-lg font-bold text-gray-900 tabular-nums">
              {formatCurrency(price, "EUR")}
            </p>
          ) : (
            <p className="text-sm text-gray-400">暂无报价</p>
          )}
          {changePct !== null && (
            <p
              className={`text-xs font-medium flex items-center justify-end gap-0.5 mt-0.5 ${
                positive ? "text-green-600" : "text-red-600"
              }`}
            >
              {positive ? <TrendingUp className="w-3 h-3" /> : <TrendingDown className="w-3 h-3" />}
              {isHolding ? (positive ? "浮盈 " : "浮亏 ") : positive ? "+" : ""}
              {formatPct(String(changePct))}
              {changeAmountStr && (
                <span className="text-gray-400 ml-1">
                  ({formatCurrency(changeAmountStr, "EUR")})
                </span>
              )}
            </p>
          )}
          {(item.ask_price || item.bid_price) && (
            <p className="text-[10px] text-gray-400 mt-1">
              {item.bid_price ? `Bid ${formatCurrency(item.bid_price, "EUR")}` : ""}
              {item.ask_price ? ` · Ask ${formatCurrency(item.ask_price, "EUR")}` : ""}
            </p>
          )}
        </div>
      </div>

      {showChart && (
        <div className="p-4 pt-2">
          <TrPriceChartView
            chart={chart}
            loading={chartLoading}
            chartRange={chartRange}
            positiveOverride={positive}
          />
        </div>
      )}

      {onRemove && (
        <div className="px-4 pb-3 flex justify-end">
          <button
            type="button"
            onClick={onRemove}
            className="text-xs text-red-500 hover:text-red-700 flex items-center gap-1"
          >
            <Trash2 className="w-3 h-3" />
            移除
          </button>
        </div>
      )}
    </div>
  );
}

function TickerSearchForm({
  onAdd,
  adding,
}: {
  onAdd: (symbol: string, name?: string) => Promise<void>;
  adding: boolean;
}) {
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<MarketSearchResult | null>(null);
  const [results, setResults] = useState<MarketSearchResult[]>([]);
  const [searching, setSearching] = useState(false);
  const [open, setOpen] = useState(false);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    const q = query.trim();
    if (selected && q.toUpperCase() === selected.symbol) {
      return;
    }
    if (selected) setSelected(null);

    if (debounceRef.current) clearTimeout(debounceRef.current);
    if (q.length < 1) {
      setResults([]);
      setOpen(false);
      return;
    }

    debounceRef.current = setTimeout(() => {
      setSearching(true);
      fetchMarketSearch(q)
        .then((rows) => {
          setResults(rows);
          setOpen(rows.length > 0);
        })
        .catch(() => {
          setResults([]);
          setOpen(false);
        })
        .finally(() => setSearching(false));
    }, 300);

    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [query, selected]);

  const pick = (item: MarketSearchResult) => {
    setSelected(item);
    setQuery(item.symbol);
    setOpen(false);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const sym = (selected?.symbol || query).trim().toUpperCase();
    if (!sym) return;
    await onAdd(sym, selected?.name);
    setQuery("");
    setSelected(null);
    setResults([]);
    setOpen(false);
  };

  return (
    <form onSubmit={handleSubmit} className="relative flex flex-wrap gap-2 items-end">
      <label className="flex-1 min-w-[180px] relative">
        <span className="text-xs text-gray-500 block mb-1">股票代码</span>
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onFocus={() => results.length > 0 && setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          placeholder="搜索，例如 AAOI、ASTS"
          className="w-full rounded-lg border-gray-300 text-sm font-mono"
          autoComplete="off"
        />
        {open && results.length > 0 && (
          <ul className="absolute z-20 left-0 right-0 mt-1 bg-white border border-gray-200 rounded-lg shadow-lg max-h-48 overflow-auto">
            {results.map((r) => (
              <li key={`${r.symbol}-${r.exchange}`}>
                <button
                  type="button"
                  className="w-full text-left px-3 py-2 hover:bg-gray-50 text-sm"
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => pick(r)}
                >
                  <span className="font-mono font-medium text-gray-900">{r.symbol}</span>
                  <span className="text-gray-600 ml-2">{r.name}</span>
                  {r.exchange && (
                    <span className="text-gray-400 text-xs ml-1">({r.exchange})</span>
                  )}
                </button>
              </li>
            ))}
          </ul>
        )}
        {searching && (
          <p className="text-[10px] text-gray-400 mt-0.5">搜索中…</p>
        )}
      </label>
      <button
        type="submit"
        disabled={adding || !query.trim()}
        className="flex items-center gap-1 px-4 py-2 bg-primary-600 text-white rounded-lg text-sm disabled:opacity-50"
      >
        <Plus className="w-4 h-4" />
        添加
      </button>
    </form>
  );
}

export default function TrDashboardPage() {
  const queryClient = useQueryClient();
  const { data, isLoading, isFetching, refetch } = useTrDashboardQuery(30);
  const [showCharts, setShowCharts] = useState(true);
  const [chartRange, setChartRange] = useState<TrChartRange>("1d");
  const [adding, setAdding] = useState(false);

  useEffect(() => {
    setShowCharts(loadShowCharts());
  }, []);

  const toggleCharts = () => {
    setShowCharts((prev) => {
      const next = !prev;
      localStorage.setItem(CHARTS_STORAGE_KEY, String(next));
      return next;
    });
  };

  const refresh = async () => {
    await refetch();
  };

  const handleAddWatch = async (symbol: string, name?: string) => {
    setAdding(true);
    try {
      await addTrWatchlistItem(symbol, name);
      await queryClient.invalidateQueries({ queryKey: trKeys.dashboard(30) });
    } catch (err) {
      alert(err instanceof Error ? err.message : "添加失败");
    } finally {
      setAdding(false);
    }
  };

  const handleRemoveWatch = async (symbol: string) => {
    try {
      await removeTrWatchlistItem(symbol);
      await queryClient.invalidateQueries({ queryKey: trKeys.dashboard(30) });
    } catch (err) {
      alert(err instanceof Error ? err.message : "移除失败");
    }
  };

  if (isLoading && !data) {
    return (
      <div className="max-w-6xl mx-auto px-4 py-16 flex justify-center">
        <RefreshCw className="w-8 h-8 animate-spin text-gray-400" />
      </div>
    );
  }

  return (
    <main className="max-w-6xl mx-auto px-4 sm:px-6 py-8 space-y-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-gray-900 flex items-center gap-2">
            <BarChart2 className="w-7 h-7" />
            看板
          </h1>
          <p className="text-sm text-gray-500 mt-1">
            持仓涨跌幅按成本价计算；Watchlist 按周期涨跌。正股 Yahoo，衍生品 TR。
          </p>
          {data?.chart_note && (
            <p className="text-xs text-gray-400 mt-0.5">{data.chart_note}</p>
          )}
          {data?.updated_at && (
            <p className="text-xs text-gray-400 mt-1">报价更新于 {formatDate(data.updated_at)}</p>
          )}
          {isFetching && data && (
            <p className="text-xs text-primary-500 mt-1 flex items-center gap-1">
              <RefreshCw className="w-3 h-3 animate-spin" />
              正在更新报价…
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={toggleCharts}
            className="flex items-center gap-2 px-4 py-2 border border-gray-200 rounded-lg text-sm hover:bg-white"
          >
            {showCharts ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            {showCharts ? "隐藏图表" : "显示图表"}
          </button>
          <button
            type="button"
            onClick={() => void refresh()}
            disabled={isFetching}
            className="flex items-center gap-2 px-4 py-2 bg-gray-900 text-white rounded-lg text-sm disabled:opacity-50"
          >
            <RefreshCw className={`w-4 h-4 ${isFetching ? "animate-spin" : ""}`} />
            刷新报价
          </button>
        </div>
      </div>

      {showCharts && (
        <TrChartRangeTabs value={chartRange} onChange={setChartRange} />
      )}

      <section className="space-y-4">
        <h2 className="text-lg font-semibold text-gray-900">当前持仓</h2>
        {!data?.holdings.length ? (
          <p className="text-sm text-gray-500">
            暂无持仓。请先{" "}
            <Link href="/" className="text-primary-600 hover:underline">
              同步 TR 持仓
            </Link>
            。
          </p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {data.holdings.map((item) => (
              <InstrumentCard
                key={item.symbol}
                item={item}
                showChart={showCharts}
                chartRange={chartRange}
              />
            ))}
          </div>
        )}
      </section>

      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold text-gray-900">Watchlist</h2>
        </div>

        <TickerSearchForm onAdd={handleAddWatch} adding={adding} />

        {!data?.watchlist.length ? (
          <p className="text-sm text-gray-500">尚未添加自选标的。</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {data.watchlist.map((item) => (
              <InstrumentCard
                key={item.symbol}
                item={item}
                showChart={showCharts}
                chartRange={chartRange}
                onRemove={() => handleRemoveWatch(item.symbol)}
              />
            ))}
          </div>
        )}
      </section>
    </main>
  );
}
