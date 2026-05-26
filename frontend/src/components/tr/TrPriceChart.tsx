"use client";

import { formatCurrency, formatNumber } from "@/lib/api";
import { useTrInstrumentChartQuery } from "@/hooks/useTrQueries";
import type { TrChartRange, TrInstrumentChartResponse } from "@/lib/types";
import { RefreshCw } from "lucide-react";
import { useMemo } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

export const TR_CHART_RANGES: { id: TrChartRange; label: string }[] = [
  { id: "1d", label: "1日" },
  { id: "1w", label: "1周" },
  { id: "1m", label: "1月" },
  { id: "1y", label: "1年" },
  { id: "max", label: "Max" },
];

export function formatTrChartTime(iso: string, range: TrChartRange): string {
  const d = new Date(iso);
  if (range === "1d" || range === "1w") {
    return d.toLocaleString("zh-CN", {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }
  return d.toLocaleDateString("zh-CN", {
    month: "short",
    day: "numeric",
    year: range === "max" ? "2-digit" : undefined,
  });
}

export function TrChartRangeTabs({
  value,
  onChange,
  className = "",
}: {
  value: TrChartRange;
  onChange: (range: TrChartRange) => void;
  className?: string;
}) {
  return (
    <div className={`flex flex-wrap gap-1 ${className}`}>
      {TR_CHART_RANGES.map((r) => (
        <button
          key={r.id}
          type="button"
          onClick={() => onChange(r.id)}
          className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
            value === r.id
              ? "bg-primary-600 text-white"
              : "bg-gray-100 text-gray-600 hover:bg-gray-200"
          }`}
        >
          {r.label}
        </button>
      ))}
    </div>
  );
}

export function TrPriceChartView({
  chart,
  loading,
  chartRange,
  heightClass = "h-36",
  positiveOverride,
}: {
  chart: TrInstrumentChartResponse | null;
  loading: boolean;
  chartRange: TrChartRange;
  heightClass?: string;
  positiveOverride?: boolean | null;
}) {
  const changePct = chart?.change_pct ? parseFloat(chart.change_pct) : null;
  const positive =
    positiveOverride ?? (changePct !== null ? changePct >= 0 : true);

  const priceLabel = "卖出价";

  const chartData = useMemo(
    () =>
      (chart?.points ?? []).map((p) => ({
        t: formatTrChartTime(p.recorded_at, chartRange),
        price: parseFloat(p.price),
        ma50: p.ma50 ? parseFloat(p.ma50) : null,
      })),
    [chart?.points, chartRange]
  );

  return (
    <div>
      {chart?.chart_note && (
        <p className="text-[10px] text-gray-400 mb-2 leading-snug">{chart.chart_note}</p>
      )}
      <div className={heightClass}>
        {loading ? (
          <div className="h-full flex items-center justify-center text-xs text-gray-400">
            <RefreshCw className="w-4 h-4 animate-spin mr-2" />
            加载走势…
          </div>
        ) : chart?.error ? (
          <div className="h-full flex items-center justify-center text-xs text-amber-600 text-center px-4">
            {chart.error}
          </div>
        ) : chartData.length >= 1 ? (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
              <XAxis dataKey="t" tick={{ fontSize: 9 }} stroke="#94a3b8" minTickGap={24} />
              <YAxis
                domain={["auto", "auto"]}
                tick={{ fontSize: 10 }}
                stroke="#94a3b8"
                width={48}
                tickFormatter={(v) => formatNumber(v)}
              />
              <Tooltip
                formatter={(v: number, n: string) => [
                  formatCurrency(v, "EUR"),
                  n === "ma50" ? "MA50" : priceLabel,
                ]}
                labelStyle={{ fontSize: 11 }}
              />
              <Line
                type="monotone"
                dataKey="price"
                stroke={positive ? "#16a34a" : "#dc2626"}
                strokeWidth={2}
                dot={chartData.length <= 30}
                activeDot={{ r: 4 }}
              />
              {chartData.some((d) => d.ma50 != null) && (
                <Line
                  type="monotone"
                  dataKey="ma50"
                  stroke="#6366f1"
                  strokeWidth={1.5}
                  strokeDasharray="4 3"
                  dot={false}
                  connectNulls={false}
                />
              )}
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <div className="h-full flex items-center justify-center text-xs text-gray-400 text-center px-4">
            暂无该周期走势数据
          </div>
        )}
      </div>
    </div>
  );
}

export function TrPriceChart({
  symbol,
  name,
  chartRange,
  enabled = true,
  heightClass = "h-36",
  positiveOverride,
}: {
  symbol: string;
  name?: string;
  chartRange: TrChartRange;
  enabled?: boolean;
  heightClass?: string;
  positiveOverride?: boolean | null;
}) {
  const { chart, loading } = useTrInstrumentChart(symbol, chartRange, name, enabled);
  if (!enabled) return null;
  return (
    <TrPriceChartView
      chart={chart}
      loading={loading}
      chartRange={chartRange}
      heightClass={heightClass}
      positiveOverride={positiveOverride}
    />
  );
}

export function useTrInstrumentChart(
  symbol: string,
  chartRange: TrChartRange,
  name?: string,
  enabled = true
) {
  const { data, isLoading } = useTrInstrumentChartQuery(
    symbol,
    chartRange,
    name,
    enabled
  );
  return { chart: (data as TrInstrumentChartResponse | null) ?? null, loading: isLoading };
}
