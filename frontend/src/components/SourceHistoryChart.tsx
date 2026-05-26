"use client";

import { formatCompactNumber, formatCurrency } from "@/lib/api";
import type { NetWorthHistoryPoint } from "@/lib/types";
import { SOURCE_COLORS, SOURCE_LABELS } from "@/lib/types";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

const SOURCE_KEYS = ["deutsche_bank", "trade_republic"] as const;

const KEY_LABELS: Record<string, string> = {
  ...SOURCE_LABELS,
};

interface Props {
  history: NetWorthHistoryPoint[];
}

export default function SourceHistoryChart({ history }: Props) {
  const data = history.map((point) => {
    const row: Record<string, string | number> = {
      date: new Date(point.snapshot_at).toLocaleDateString("zh-CN", {
        month: "short",
        day: "numeric",
      }),
    };
    for (const key of SOURCE_KEYS) {
      const val = point.breakdown[key];
      row[key] = val ? parseFloat(val) : 0;
    }
    return row;
  });

  const hasData = data.some((row) =>
    SOURCE_KEYS.some((key) => (row[key] as number) > 0)
  );

  return (
    <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6">
      <h2 className="text-lg font-semibold text-gray-900 mb-2">各来源资产曲线</h2>
      <p className="text-xs text-gray-400 mb-4">
        德意志银行 / Trade Republic（来自 CSV、PDF 或 API 导入）
      </p>

      {!hasData ? (
        <p className="text-gray-400 text-sm text-center py-16">暂无分来源历史数据</p>
      ) : (
        <ResponsiveContainer width="100%" height={320}>
          <LineChart data={data}>
            <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
            <XAxis dataKey="date" tick={{ fontSize: 12, fill: "#9ca3af" }} />
            <YAxis
              tick={{ fontSize: 12, fill: "#9ca3af" }}
              tickFormatter={(v) => formatCompactNumber(v)}
            />
            <Tooltip
              formatter={(value: number, name: string) => [
                formatCurrency(value, "EUR"),
                KEY_LABELS[name] || name,
              ]}
            />
            <Legend formatter={(value) => KEY_LABELS[value] || value} />
            {SOURCE_KEYS.map((key) => (
              <Line
                key={key}
                type="monotone"
                dataKey={key}
                name={key}
                stroke={SOURCE_COLORS[key]}
                strokeWidth={2}
                dot={false}
                connectNulls
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}
