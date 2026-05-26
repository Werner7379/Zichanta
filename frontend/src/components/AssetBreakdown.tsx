"use client";

import { formatCurrency, formatWeight } from "@/lib/api";
import type { SourceBreakdown } from "@/lib/types";
import { SOURCE_COLORS, getBreakdownKey, getCategoryColor } from "@/lib/types";

interface Props {
  breakdown: SourceBreakdown[];
  totalEur: string;
}

function getItemColor(item: SourceBreakdown): string {
  if (item.category_id !== null) {
    return getCategoryColor(item.category_id, item.source_label);
  }
  const autoColor = SOURCE_COLORS[item.source as keyof typeof SOURCE_COLORS];
  return autoColor || "#6b7280";
}

export default function AssetBreakdown({ breakdown, totalEur }: Props) {
  const visible = breakdown.filter((b) => b.source !== "paypal");
  const total = visible.reduce((sum, b) => sum + parseFloat(b.total_eur), 0) || parseFloat(totalEur) || 1;

  return (
    <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6">
      <h2 className="text-lg font-semibold text-gray-900 mb-6">资产来源分解</h2>

      {visible.length === 0 ? (
        <p className="text-gray-400 text-sm text-center py-8">
          暂无资产数据，请先同步数据源或创建自定义类目
        </p>
      ) : (
        <div className="space-y-4">
          {visible.map((item) => {
            const pct = (parseFloat(item.total_eur) / total) * 100;
            const color = getItemColor(item);

            return (
              <div key={getBreakdownKey(item)}>
                <div className="flex items-center justify-between mb-1.5">
                  <div className="flex items-center gap-2">
                    <div
                      className="w-3 h-3 rounded-full"
                      style={{ backgroundColor: color }}
                    />
                    <span className="text-sm font-medium text-gray-700">
                      {item.source_label}
                    </span>
                    <span className="text-xs text-gray-400">
                      ({item.asset_count} 项)
                    </span>
                  </div>
                  <span className="text-sm font-semibold text-gray-900">
                    {formatCurrency(item.total_eur, "EUR")}
                  </span>
                </div>
                <div className="w-full bg-gray-100 rounded-full h-2">
                  <div
                    className="h-2 rounded-full transition-all duration-500"
                    style={{
                      width: `${Math.min(pct, 100)}%`,
                      backgroundColor: color,
                    }}
                  />
                </div>
                <div className="flex justify-between mt-1">
                  <span className="text-xs text-gray-400">
                    {formatWeight(pct)}
                  </span>
                  <span className="text-xs text-gray-400">
                    ≈ {formatCurrency(item.total_cny, "CNY")}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
