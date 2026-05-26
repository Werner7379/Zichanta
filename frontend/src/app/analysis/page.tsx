"use client";

import { fetchDashboard } from "@/lib/api";
import { breakdownFromHistoryPoint } from "@/lib/historyRange";
import { useHistoryDateRange } from "@/hooks/useHistoryDateRange";
import type { DashboardData } from "@/lib/types";
import { RefreshCw } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import AssetPieChart from "@/components/AssetPieChart";
import DateRangeFilterBar from "@/components/DateRangeFilterBar";
import NetWorthChart from "@/components/NetWorthChart";
import SourceHistoryChart from "@/components/SourceHistoryChart";
import TransactionPanel from "@/components/TransactionPanel";

const CSV_SOURCES = ["deutsche_bank", "paypal", "trade_republic"] as const;

export default function AnalysisPage() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [activeSource, setActiveSource] = useState<(typeof CSV_SOURCES)[number]>("deutsche_bank");

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const dashboard = await fetchDashboard();
      setData(dashboard);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const {
    bounds,
    startTime,
    endTime,
    setRange,
    applyPreset,
    activePreset,
    filteredHistory,
    startDate,
    endDate,
    hasRange,
    isFiltered,
  } = useHistoryDateRange(data?.history ?? []);

  const pieAtRangeEnd = useMemo(() => {
    if (!data || filteredHistory.length === 0) {
      return {
        breakdown: data?.net_worth.breakdown ?? [],
        totalEur: data?.net_worth.total_eur ?? "0",
        subtitle: "当前快照",
      };
    }
    const last = filteredHistory[filteredHistory.length - 1];
    const { breakdown, totalEur } = breakdownFromHistoryPoint(
      last,
      data.net_worth.breakdown
    );
    return {
      breakdown,
      totalEur,
      subtitle: `截至 ${new Date(last.snapshot_at).toLocaleDateString("zh-CN")}`,
    };
  }, [data, filteredHistory]);

  return (
    <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-8 bg-gray-50 min-h-screen">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">资产分析</h1>
          <p className="text-sm text-gray-500 mt-0.5">饼图 · 分源曲线 · 交易记录</p>
        </div>
        <button
          type="button"
          onClick={loadData}
          disabled={loading}
          className="flex items-center gap-2 px-4 py-2 border border-gray-200 rounded-lg text-sm hover:bg-white disabled:opacity-50"
        >
          <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
          刷新
        </button>
      </div>
        {data && bounds && (
          <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6">
            <DateRangeFilterBar
              bounds={bounds}
              startTime={startTime}
              endTime={endTime}
              onChange={setRange}
              activePreset={activePreset}
              onPreset={applyPreset}
              disabled={!hasRange}
              hint={
                filteredHistory.length > 0
                  ? `已选范围内 ${filteredHistory.length} 个数据点，图表与交易列表同步更新${
                      isFiltered ? "" : "（全部历史）"
                    }`
                  : undefined
              }
            />
          </div>
        )}

        {data && (
          <>
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
              <AssetPieChart
                breakdown={pieAtRangeEnd.breakdown}
                totalEur={pieAtRangeEnd.totalEur}
                subtitle={pieAtRangeEnd.subtitle}
              />
              <NetWorthChart history={filteredHistory} />
            </div>

            <SourceHistoryChart history={filteredHistory} />

            <div>
              <div className="flex flex-wrap gap-2 mb-4">
                {CSV_SOURCES.map((source) => (
                  <button
                    key={source}
                    onClick={() => setActiveSource(source)}
                    className={`px-4 py-2 rounded-lg text-sm font-medium transition-colors ${
                      activeSource === source
                        ? "bg-gray-900 text-white"
                        : "bg-white border border-gray-200 text-gray-600 hover:bg-gray-50"
                    }`}
                  >
                    {{
                      deutsche_bank: "德意志银行",
                      paypal: "PayPal",
                      trade_republic: "Trade Republic",
                    }[source]}
                  </button>
                ))}
              </div>
              <TransactionPanel
                source={activeSource}
                startDate={startDate || undefined}
                endDate={endDate || undefined}
              />
            </div>
          </>
        )}
    </main>
  );
}
