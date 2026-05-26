"use client";

import DateRangeFilterBar from "@/components/DateRangeFilterBar";
import { useTrDateBoundsQuery } from "@/hooks/useTrQueries";
import {
  useTrDateRange,
  type TrDatePresetId,
} from "@/hooks/useTrDateRange";
import type { TrDateBounds } from "@/lib/types";
import { createContext, useContext } from "react";

interface TrDateRangeContextValue {
  loading: boolean;
  dateBounds: TrDateBounds | null;
  bounds: ReturnType<typeof useTrDateRange>["bounds"];
  startTime: number;
  endTime: number;
  setRange: (start: number, end: number) => void;
  applyPreset: (preset: TrDatePresetId) => void;
  activePreset: TrDatePresetId;
  startDate: string;
  endDate: string;
  hasRange: boolean;
  isFiltered: boolean;
}

const TrDateRangeContext = createContext<TrDateRangeContextValue | null>(null);

export function useTrDateRangeContext() {
  const ctx = useContext(TrDateRangeContext);
  if (!ctx) {
    throw new Error("useTrDateRangeContext must be used within TrDateRangeProvider");
  }
  return ctx;
}

export function TrDateRangeProvider({ children }: { children: React.ReactNode }) {
  const { data, isLoading } = useTrDateBoundsQuery();
  const dateBounds: TrDateBounds | null = data ?? null;
  const loading = isLoading;

  const range = useTrDateRange(dateBounds);

  return (
    <TrDateRangeContext.Provider value={{ ...range, loading, dateBounds }}>
      <div className="bg-gray-50 min-h-screen">
        {!loading && dateBounds?.min && dateBounds?.max && range.bounds && (
          <div className="border-b border-gray-100 bg-white">
            <div className="max-w-6xl mx-auto px-4 sm:px-6 py-4">
              <DateRangeFilterBar
                bounds={range.bounds}
                startTime={range.startTime}
                endTime={range.endTime}
                onChange={range.setRange}
                activePreset={range.activePreset}
                onPreset={range.applyPreset}
                disabled={!range.hasRange}
                hint={
                  range.isFiltered
                    ? "已实现盈亏、费用与月度图表按所选时段统计；当前持仓与浮盈浮亏来自 TR API 实时同步"
                    : "可点快捷按钮或拖动滑块；持仓数据始终来自 API"
                }
              />
            </div>
          </div>
        )}
        {children}
      </div>
    </TrDateRangeContext.Provider>
  );
}
