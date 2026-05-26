"use client";

import {
  MIN_RANGE_GAP_MS,
  filterHistoryByRange,
  getHistoryBounds,
  msToDateString,
  type HistoryBounds,
} from "@/lib/historyRange";
import type { NetWorthHistoryPoint } from "@/lib/types";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  computePresetRange,
  type TrDatePresetId,
} from "@/hooks/useTrDateRange";

function clampRange(bounds: HistoryBounds, start: number, end: number) {
  const gap = Math.min(MIN_RANGE_GAP_MS, Math.max(1, bounds.max - bounds.min));
  let s = Math.max(bounds.min, Math.min(start, bounds.max - gap));
  let e = Math.min(bounds.max, Math.max(end, bounds.min + gap));
  if (s > e - gap) s = e - gap;
  if (e < s + gap) e = s + gap;
  return { start: s, end: e };
}

export function useHistoryDateRange(history: NetWorthHistoryPoint[]) {
  const bounds = useMemo(() => getHistoryBounds(history), [history]);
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

  const filteredHistory = useMemo(() => {
    if (startTime === null || endTime === null) return history;
    return filterHistoryByRange(history, startTime, endTime);
  }, [history, startTime, endTime]);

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
    filteredHistory,
    startDate,
    endDate,
    hasRange: bounds !== null && bounds.max > bounds.min,
    isFiltered,
  };
}
