"use client";

import { formatCompactNumber, formatCurrency } from "@/lib/api";
import type { NetWorthHistoryPoint } from "@/lib/types";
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

interface Props {
  history: NetWorthHistoryPoint[];
}

function excludePayPalFromPoint(point: NetWorthHistoryPoint) {
  const paypalEur = parseFloat(point.breakdown.paypal || "0");
  const totalEur = parseFloat(point.total_eur);
  const totalCny = parseFloat(point.total_cny);
  if (!paypalEur || paypalEur <= 0) {
    return { eur: totalEur, cny: totalCny };
  }
  const eur = totalEur - paypalEur;
  const cny = totalEur > 0 ? totalCny * (eur / totalEur) : 0;
  return { eur, cny };
}

export default function NetWorthChart({ history }: Props) {
  const data = history.map((point) => {
    const { eur, cny } = excludePayPalFromPoint(point);
    return {
      date: new Date(point.snapshot_at).toLocaleDateString("zh-CN", {
        month: "short",
        day: "numeric",
      }),
      EUR: eur,
      CNY: cny,
    };
  });

  return (
    <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6">
      <h2 className="text-lg font-semibold text-gray-900 mb-6">净资产历史趋势</h2>
      {history.length > 0 && (
        <p className="text-xs text-gray-400 mb-4 -mt-4">
          共 {history.length} 个数据点 · 不含 PayPal（PayPal 交易见分析页）
        </p>
      )}

      {data.length === 0 ? (
        <p className="text-gray-400 text-sm text-center py-16">
          暂无历史数据，同步后将自动生成快照
        </p>
      ) : (
        <ResponsiveContainer width="100%" height={320}>
          <LineChart data={data}>
            <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
            <XAxis
              dataKey="date"
              tick={{ fontSize: 12, fill: "#9ca3af" }}
              axisLine={{ stroke: "#e5e7eb" }}
            />
            <YAxis
              tick={{ fontSize: 12, fill: "#9ca3af" }}
              axisLine={{ stroke: "#e5e7eb" }}
              tickFormatter={(v) => formatCompactNumber(v)}
            />
            <Tooltip
              formatter={(value: number, name: string) => [
                formatCurrency(value, name),
                name === "EUR" ? "欧元" : "人民币",
              ]}
              labelStyle={{ color: "#374151" }}
            />
            <Legend
              formatter={(value) => (value === "EUR" ? "欧元 (EUR)" : "人民币 (CNY)")}
            />
            <Line
              type="monotone"
              dataKey="EUR"
              stroke="#2563eb"
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 4 }}
            />
            <Line
              type="monotone"
              dataKey="CNY"
              stroke="#dc2626"
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 4 }}
            />
          </LineChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}
