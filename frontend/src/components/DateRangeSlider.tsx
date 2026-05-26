"use client";

interface Props {
  minTime: number;
  maxTime: number;
  startTime: number;
  endTime: number;
  onChange: (start: number, end: number) => void;
  disabled?: boolean;
}

function formatDate(ms: number) {
  return new Date(ms).toLocaleDateString("zh-CN", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export default function DateRangeSlider({
  minTime,
  maxTime,
  startTime,
  endTime,
  onChange,
  disabled,
}: Props) {
  const span = Math.max(maxTime - minTime, 1);
  const startPct = ((startTime - minTime) / span) * 100;
  const endPct = ((endTime - minTime) / span) * 100;

  if (disabled || minTime >= maxTime) {
    return (
      <p className="text-sm text-gray-400">
        历史数据不足，无法调整时间段
      </p>
    );
  }

  return (
    <div className="space-y-4 select-none">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-gray-500">
        <span>最早 {formatDate(minTime)}</span>
        <span className="text-sm font-medium text-gray-800 bg-gray-50 px-3 py-1 rounded-full">
          {formatDate(startTime)} — {formatDate(endTime)}
        </span>
        <span>最新 {formatDate(maxTime)}</span>
      </div>

      <div className="relative h-10 mx-1">
        <div className="absolute left-0 right-0 top-1/2 -translate-y-1/2 h-1.5 bg-gray-200 rounded-full" />
        <div
          className="absolute top-1/2 -translate-y-1/2 h-1.5 bg-primary-600 rounded-full"
          style={{
            left: `${startPct}%`,
            width: `${Math.max(endPct - startPct, 0)}%`,
          }}
        />
        <input
          type="range"
          min={minTime}
          max={maxTime}
          value={startTime}
          aria-label="起始时间"
          onChange={(e) => onChange(Number(e.target.value), endTime)}
          className="range-thumb absolute inset-0 w-full pointer-events-none appearance-none bg-transparent z-20"
          style={{ zIndex: startTime > maxTime - (maxTime - minTime) / 2 ? 30 : 20 }}
        />
        <input
          type="range"
          min={minTime}
          max={maxTime}
          value={endTime}
          aria-label="结束时间"
          onChange={(e) => onChange(startTime, Number(e.target.value))}
          className="range-thumb absolute inset-0 w-full pointer-events-none appearance-none bg-transparent z-20"
          style={{ zIndex: endTime <= minTime + (maxTime - minTime) / 2 ? 30 : 20 }}
        />
      </div>
    </div>
  );
}
