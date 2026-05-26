"use client";

import DateRangeSlider from "@/components/DateRangeSlider";
import { TR_DATE_PRESETS, type TrDatePresetId } from "@/hooks/useTrDateRange";
import type { HistoryBounds } from "@/lib/historyRange";

interface DateRangeFilterBarProps {
  title?: string;
  bounds: HistoryBounds;
  startTime: number;
  endTime: number;
  onChange: (start: number, end: number) => void;
  activePreset: TrDatePresetId;
  onPreset: (preset: TrDatePresetId) => void;
  disabled?: boolean;
  hint?: string;
  className?: string;
}

export default function DateRangeFilterBar({
  title = "时间段筛选",
  bounds,
  startTime,
  endTime,
  onChange,
  activePreset,
  onPreset,
  disabled = false,
  hint,
  className = "",
}: DateRangeFilterBarProps) {
  return (
    <div className={`space-y-3 ${className}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-medium text-gray-700">{title}</h2>
        <div className="flex flex-wrap gap-2">
          {TR_DATE_PRESETS.map((preset) => (
            <button
              key={preset.id}
              type="button"
              onClick={() => onPreset(preset.id)}
              disabled={disabled}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors disabled:opacity-50 ${
                activePreset === preset.id
                  ? "bg-gray-900 text-white"
                  : "bg-gray-100 text-gray-600 hover:bg-gray-200"
              }`}
            >
              {preset.label}
            </button>
          ))}
        </div>
      </div>
      <DateRangeSlider
        minTime={bounds.min}
        maxTime={bounds.max}
        startTime={startTime}
        endTime={endTime}
        onChange={onChange}
        disabled={disabled}
      />
      {hint ? <p className="text-xs text-gray-400">{hint}</p> : null}
    </div>
  );
}
