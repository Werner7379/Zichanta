"use client";

import { formatCurrency } from "@/lib/api";
import type { NormalizedAsset, SourceSyncStatus } from "@/lib/types";
import { SOURCE_COLORS, type AssetSource } from "@/lib/types";

interface Props {
  assets: NormalizedAsset[];
  syncStatus: SourceSyncStatus[];
}

function sourceLabel(asset: NormalizedAsset, syncStatus: SourceSyncStatus[]) {
  return (
    asset.category_name ||
    syncStatus.find((s) => s.source === asset.source)?.source_label ||
    asset.source
  );
}

function sourceColor(source: string) {
  return SOURCE_COLORS[source as AssetSource] ?? "#6b7280";
}

export default function AssetDetailCards({ assets, syncStatus }: Props) {
  if (assets.length === 0) return null;

  const sorted = [...assets].sort(
    (a, b) => parseFloat(b.value_eur) - parseFloat(a.value_eur)
  );

  return (
    <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6">
      <div className="flex items-center justify-between mb-5">
        <h2 className="text-lg font-semibold text-gray-900">资产明细</h2>
        <span className="text-xs text-gray-400">{sorted.length} 项</span>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4">
        {sorted.map((asset) => {
          const label = sourceLabel(asset, syncStatus);
          const color = sourceColor(asset.source);

          return (
            <article
              key={`${asset.source}-${asset.id}-${asset.symbol ?? asset.name}`}
              className="rounded-xl border border-gray-100 bg-gray-50/40 p-4 hover:border-gray-200 hover:bg-white transition-colors"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0 flex-1">
                  <h3 className="font-medium text-gray-900 truncate" title={asset.name}>
                    {asset.name}
                  </h3>
                  {asset.symbol && (
                    <p className="text-xs text-gray-400 font-mono mt-0.5 truncate">
                      {asset.symbol}
                    </p>
                  )}
                </div>
                <span
                  className="shrink-0 text-[10px] font-medium px-2 py-0.5 rounded-full text-white"
                  style={{ backgroundColor: color }}
                >
                  {label}
                </span>
              </div>

              <div className="mt-4 space-y-1">
                <p className="text-xl font-bold text-gray-900 tracking-tight">
                  {formatCurrency(asset.value_eur, "EUR")}
                </p>
                <p className="text-sm text-gray-500">
                  ≈ {formatCurrency(asset.value_cny, "CNY")}
                </p>
                <p className="text-xs text-gray-400 pt-1">
                  原币 {formatCurrency(asset.value, asset.currency)}
                </p>
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
