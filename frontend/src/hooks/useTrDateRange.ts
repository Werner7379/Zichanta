"use client";

import {
  MIN_RANGE_GAP_MS,
  msToDateString,
  type HistoryBounds,
} from "@/lib/historyRange";
import type { TrDateBounds } from "@/lib/types";
import { useCallback, useEffect, useMemo, useState } from "react";

export type TrDatePresetId =
  | "all"
  | "this_year"
  | "last_year"
  | "past_year"
  | "past_month"
  | "past_week";

export interface TrDatePreset {
  id: TrDatePresetId;
  label: string;
}

export const TR_DATE_PRESETS: TrDatePreset[] = [
  { id: "all", label: "全部" },
  { id: "this_year", label: "今年" },
  { id: "last_year", label: "去年" },
  { id: "past_year", label: "过去一年" },
  { id: "past_month", label: "过去一个月" },
  { id: "past_week", label: "过去一周" },
];

export function trBoundsToMs(bounds: TrDateBounds | null): HistoryBounds | null {
  if (!bounds?.min || !bounds?.max) return null;
  const min = new Date(`${bounds.min}T00:00:00`).getTime();
  const max = new Date(`${bounds.max}T23:59:59`).getTime();
  if (Number.isNaN(min) || Number.isNaN(max) || min >= max) return null;
  return { min, max };
}

function clampRange(bounds: HistoryBounds, start: number, end: number) {
  const gap = Math.min(MIN_RANGE_GAP_MS, Math.max(1, bounds.max - bounds.min));
  let s = Math.max(bounds.min, Math.min(start, bounds.max - gap));
  let e = Math.min(bounds.max, Math.max(end, bounds.min + gap));
  if (s > e - gap) s = e - gap;
  if (e < s + gap) e = s + gap;
  return { start: s, end: e };
}

export function computePresetRange(
  preset: TrDatePresetId,
  bounds: HistoryBounds
): { start: number; end: number } {
  const end = bounds.max;
  const endDate = new Date(end);
  const year = endDate.getFullYear();

  switch (preset) {
    case "all":
      return { start: bounds.min, end: bounds.max };
    case "this_year": {
      const start = new Date(year, 0, 1, 0, 0, 0, 0).getTime();
      return clampRange(bounds, start, end);
    }
    case "last_year": {
      const start = new Date(year - 1, 0, 1, 0, 0, 0, 0).getTime();
      const lastEnd = new Date(year - 1, 11, 31, 23, 59, 59, 999).getTime();
      return clampRange(bounds, start, Math.min(lastEnd, bounds.max));
    }
    case "past_year":
      return clampRange(bounds, end - 365 * 24 * 60 * 60 * 1000, end);
    case "past_month":
      return clampRange(bounds, end - 30 * 24 * 60 * 60 * 1000, end);
    case "past_week":
      return clampRange(bounds, end - 7 * 24 * 60 * 60 * 1000, end);
    default:
      return { start: bounds.min, end: bounds.max };
  }
}

export function useTrDateRange(dateBounds: TrDateBounds | null) {
  const bounds = useMemo(() => trBoundsToMs(dateBounds), [dateBounds?.min, dateBounds?.max]);
  const [startTime, setStartTime] = useState<number | null>(null);
  const [endTime, setEndTime] = useState<number | null>(null);
  const [activePreset, setActivePreset] = useState<TrDatePresetId>("all");

  useEffect(() => {
    if (!bounds) {
      setStartTime(null);
      setEndTime(null);
      setActivePreset("all");
      return;
    }
    setStartTime(bounds.min);
    setEndTime(bounds.max);
    setActivePreset("all");
  }, [bounds?.min, bounds?.max]);

  const setRange = useCallback(
    (start: number, end: number) => {
      if (!bounds) return;
      const next = clampRange(bounds, start, end);
      setStartTime(next.start);
      setEndTime(next.end);
      setActivePreset("all");
    },
    [bounds]
  );

  const applyPreset = useCallback(
    (preset: TrDatePresetId) => {
      if (!bounds) return;
      const next = computePresetRange(preset, bounds);
      setStartTime(next.start);
      setEndTime(next.end);
      setActivePreset(preset);
    },
    [bounds]
  );

  const startDate = startTime !== null ? msToDateString(startTime) : "";
  const endDate = endTime !== null ? msToDateString(endTime) : "";

  const isFiltered =
    bounds !== null &&
    startTime !== null &&
    endTime !== null &&
    (startTime > bounds.min || endTime < bounds.max);

  return {
    bounds,
    startTime: startTime ?? bounds?.min ?? 0,
    endTime: endTime ?? bounds?.max ?? 0,
    setRange,
    applyPreset,
    activePreset,
    startDate,
    endDate,
    hasRange: bounds !== null && bounds.max > bounds.min,
    isFiltered,
  };
}
