"use client";

import { fetchDashboard, syncSource } from "@/lib/api";
import type { DashboardData } from "@/lib/types";
import { useAppRefresh } from "@/contexts/AppRefreshContext";
import AssetBreakdown from "@/components/AssetBreakdown";
import AssetDetailCards from "@/components/AssetDetailCards";
import DateRangeFilterBar from "@/components/DateRangeFilterBar";
import GettingStarted from "@/components/GettingStarted";
import NetWorthCards from "@/components/NetWorthCards";
import NetWorthChart from "@/components/NetWorthChart";
import SourceHistoryChart from "@/components/SourceHistoryChart";
import SyncStatusPanel from "@/components/SyncStatusPanel";
import { useHistoryDateRange } from "@/hooks/useHistoryDateRange";
import { RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

export default function Dashboard() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      setError(null);
      const dashboard = await fetchDashboard();
      setData(dashboard);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useAppRefresh(loadData);

  useEffect(() => {
    loadData();
    const params = new URLSearchParams(window.location.search);
    if (params.get("finapi") === "connected") {
      window.history.replaceState({}, "", window.location.pathname);
      window.dispatchEvent(new CustomEvent("open-data-source", { detail: "db" }));
    }
  }, [loadData]);

  const {
    bounds,
    startTime,
    endTime,
    setRange,
    applyPreset,
    activePreset,
    filteredHistory,
    hasRange,
    isFiltered,
  } = useHistoryDateRange(data?.history ?? []);

  const handleSyncSource = async (source: string) => {
    setSyncing(source);
    try {
      await syncSource(source);
      await loadData();
    } catch (err) {
      alert(err instanceof Error ? err.message : "同步失败");
    } finally {
      setSyncing(null);
    }
  };

  if (loading) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center">
        <div className="flex flex-col items-center gap-3">
          <RefreshCw className="w-8 h-8 text-primary-600 animate-spin" />
          <p className="text-gray-500 text-sm">加载中...</p>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center">
        <div className="text-center">
          <p className="text-red-500 mb-4">{error}</p>
          <button
            onClick={loadData}
            className="px-4 py-2 bg-primary-600 text-white rounded-lg text-sm"
          >
            重试
          </button>
        </div>
      </div>
    );
  }

  if (!data) return null;

  return (
    <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-8">
      {data.net_worth.assets.length === 0 && <GettingStarted />}

      <NetWorthCards
        totalEur={data.net_worth.total_eur}
        totalCny={data.net_worth.total_cny}
        snapshotAt={data.net_worth.snapshot_at}
      />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
        <div className="lg:col-span-2 space-y-8">
          {bounds && (
            <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6">
              <DateRangeFilterBar
                title="历史时间段"
                bounds={bounds}
                startTime={startTime}
                endTime={endTime}
                onChange={setRange}
                activePreset={activePreset}
                onPreset={applyPreset}
                disabled={!hasRange}
                hint={
                  isFiltered
                    ? `已选范围内 ${filteredHistory.length} 个净资产快照`
                    : "拖动滑块或使用快捷按钮筛选净资产曲线"
                }
              />
            </div>
          )}
          <NetWorthChart history={filteredHistory} />
          <SourceHistoryChart history={filteredHistory} />
        </div>
        <div>
          <SyncStatusPanel
            statuses={data.sync_status}
            onSync={handleSyncSource}
            syncing={syncing}
          />
        </div>
      </div>

      <AssetBreakdown
        breakdown={data.net_worth.breakdown}
        totalEur={data.net_worth.total_eur}
      />

      {data.net_worth.assets.length > 0 && (
        <AssetDetailCards
          assets={data.net_worth.assets}
          syncStatus={data.sync_status}
        />
      )}
    </main>
  );
}
