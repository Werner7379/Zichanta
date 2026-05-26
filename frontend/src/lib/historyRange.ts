import type { NetWorthHistoryPoint, SourceBreakdown } from "./types";
import { SOURCE_LABELS, type AssetSource } from "./types";

export const MIN_RANGE_GAP_MS = 24 * 60 * 60 * 1000;

export interface HistoryBounds {
  min: number;
  max: number;
}

export function getHistoryBounds(history: NetWorthHistoryPoint[]): HistoryBounds | null {
  if (history.length === 0) return null;
  const times = history.map((p) => new Date(p.snapshot_at).getTime());
  return { min: Math.min(...times), max: Math.max(...times) };
}

export function filterHistoryByRange(
  history: NetWorthHistoryPoint[],
  startMs: number,
  endMs: number
): NetWorthHistoryPoint[] {
  return history.filter((p) => {
    const t = new Date(p.snapshot_at).getTime();
    return t >= startMs && t <= endMs;
  });
}

export function msToDateString(ms: number): string {
  const d = new Date(ms);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

/** 从历史点 breakdown 生成饼图用的 SourceBreakdown（优先用当前 breakdown 的标签） */
export function breakdownFromHistoryPoint(
  point: NetWorthHistoryPoint,
  labelSource: SourceBreakdown[]
): { breakdown: SourceBreakdown[]; totalEur: string } {
  const labelMap = new Map<string, SourceBreakdown>();
  for (const item of labelSource) {
    const key =
      item.category_id !== null ? `category:${item.category_id}` : item.source;
    labelMap.set(key, item);
  }

  const breakdown: SourceBreakdown[] = [];
  let total = 0;

  for (const [key, raw] of Object.entries(point.breakdown)) {
    if (key === "paypal") continue;
    const eur = parseFloat(raw);
    if (!eur || eur <= 0) continue;
    total += eur;

    const known = labelMap.get(key);
    const isCategory = key.startsWith("category:");
    const categoryId = isCategory ? parseInt(key.split(":")[1], 10) : null;
    const sourceKey = isCategory ? "custom" : key;

    breakdown.push({
      source: known?.source ?? sourceKey,
      source_label:
        known?.source_label ??
        (isCategory
          ? `类目 #${categoryId}`
          : SOURCE_LABELS[sourceKey as AssetSource] ?? sourceKey),
      category_id: known?.category_id ?? categoryId,
      total_eur: raw,
      total_cny: known?.total_cny ?? "0",
      asset_count: known?.asset_count ?? 0,
      last_updated: point.snapshot_at,
    });
  }

  breakdown.sort((a, b) => parseFloat(b.total_eur) - parseFloat(a.total_eur));
  return { breakdown, totalEur: total.toFixed(2) };
}
