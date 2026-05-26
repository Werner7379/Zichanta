"use client";

import {
  fetchTrCompanies,
  fetchTrCompanyDetail,
  fetchTrDashboard,
  fetchTrDateBounds,
  fetchTrInstrumentChart,
  fetchTrPortfolioOverview,
  fetchTrTimingReview,
} from "@/lib/api";
import type { TrChartRange } from "@/lib/types";
import { useQuery } from "@tanstack/react-query";

export const trKeys = {
  all: ["tr"] as const,
  dashboard: (days: number) => [...trKeys.all, "dashboard", days] as const,
  overview: (startDate?: string, endDate?: string) =>
    [...trKeys.all, "overview", startDate || "", endDate || ""] as const,
  companies: (startDate?: string, endDate?: string) =>
    [...trKeys.all, "companies", startDate || "", endDate || ""] as const,
  timing: (limit: number) => [...trKeys.all, "timing", limit] as const,
  company: (symbol: string, startDate?: string, endDate?: string) =>
    [...trKeys.all, "company", symbol, startDate || "", endDate || ""] as const,
  dateBounds: () => [...trKeys.all, "date-bounds"] as const,
  chart: (symbol: string, range: TrChartRange, name?: string) =>
    [...trKeys.all, "chart", symbol, range, name || ""] as const,
};

export function useTrDashboardQuery(historyDays = 30) {
  return useQuery({
    queryKey: trKeys.dashboard(historyDays),
    queryFn: () => fetchTrDashboard(historyDays),
    staleTime: 60 * 1000,
  });
}

export function useTrOverviewQuery(startDate?: string, endDate?: string) {
  return useQuery({
    queryKey: trKeys.overview(startDate, endDate),
    queryFn: () =>
      fetchTrPortfolioOverview(false, startDate || undefined, endDate || undefined),
    staleTime: 8 * 60 * 1000,
  });
}

export function useTrCompaniesQuery(startDate?: string, endDate?: string) {
  return useQuery({
    queryKey: trKeys.companies(startDate, endDate),
    queryFn: () => fetchTrCompanies(startDate || undefined, endDate || undefined),
    staleTime: 8 * 60 * 1000,
  });
}

export function useTrTimingQuery(limit = 5) {
  return useQuery({
    queryKey: trKeys.timing(limit),
    queryFn: () => fetchTrTimingReview(limit),
    staleTime: 10 * 60 * 1000,
  });
}

export function useTrCompanyDetailQuery(
  symbol: string,
  startDate?: string,
  endDate?: string
) {
  return useQuery({
    queryKey: trKeys.company(symbol, startDate, endDate),
    queryFn: () =>
      fetchTrCompanyDetail(symbol, startDate || undefined, endDate || undefined),
    enabled: Boolean(symbol),
    staleTime: 8 * 60 * 1000,
  });
}

export function useTrDateBoundsQuery() {
  return useQuery({
    queryKey: trKeys.dateBounds(),
    queryFn: fetchTrDateBounds,
    staleTime: 10 * 60 * 1000,
  });
}

export function useTrInstrumentChartQuery(
  symbol: string,
  chartRange: TrChartRange,
  name?: string,
  enabled = true
) {
  return useQuery({
    queryKey: trKeys.chart(symbol, chartRange, name),
    queryFn: () => fetchTrInstrumentChart(symbol, chartRange, name),
    enabled: Boolean(symbol) && enabled,
    staleTime: chartRange === "1d" ? 5 * 60 * 1000 : 30 * 60 * 1000,
  });
}
