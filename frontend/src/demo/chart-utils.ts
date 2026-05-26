import type { TrChartPoint, TrChartRange, TrInstrumentChartResponse } from "@/lib/types";

const RANGE_LABELS: Record<TrChartRange, string> = {
  "1d": "1日",
  "1w": "1周",
  "1m": "1月",
  "1y": "1年",
  max: "Max",
};

const RANGE_DAYS: Record<TrChartRange, number> = {
  "1d": 1,
  "1w": 7,
  "1m": 30,
  "1y": 365,
  max: 730,
};

function seedFromSymbol(symbol: string): number {
  let h = 0;
  for (let i = 0; i < symbol.length; i += 1) {
    h = (h * 31 + symbol.charCodeAt(i)) >>> 0;
  }
  return h || 1;
}

function pseudo(i: number, seed: number): number {
  const x = Math.sin(i * 12.9898 + seed * 78.233) * 43758.5453;
  return x - Math.floor(x);
}

export function buildDemoChart(
  symbol: string,
  name: string,
  range: TrChartRange,
  basePrice: number
): TrInstrumentChartResponse {
  const seed = seedFromSymbol(symbol);
  const days = RANGE_DAYS[range];
  const now = Date.now();
  const points: TrChartPoint[] = [];
  let prev = basePrice * (0.92 + pseudo(0, seed) * 0.06);

  for (let i = days; i >= 0; i -= 1) {
    const t = new Date(now - i * 86_400_000);
    const drift = (days - i) / Math.max(days, 1) * 0.08 - 0.02;
    const wave = Math.sin((days - i) / 8 + seed) * 0.025;
    const noise = (pseudo(i, seed) - 0.5) * 0.018;
    prev = Math.max(0.01, prev * (1 + drift / days + wave + noise));
    const ma50 =
      i <= days - 50
        ? (prev * (0.985 + pseudo(i + 99, seed) * 0.03)).toFixed(2)
        : null;
    points.push({
      recorded_at: t.toISOString(),
      price: prev.toFixed(2),
      ma50,
    });
  }

  const last = parseFloat(points[points.length - 1]?.price ?? String(basePrice));
  const first = parseFloat(points[0]?.price ?? String(basePrice));
  const change = last - first;
  const changePct = first > 0 ? (change / first) * 100 : 0;

  return {
    symbol,
    range,
    range_label: RANGE_LABELS[range],
    current_price: last.toFixed(2),
    change_amount: change.toFixed(2),
    change_pct: changePct.toFixed(2),
    pe_ratio: symbol.startsWith("US") ? "32.40" : null,
    forward_pe: symbol.startsWith("US") ? "28.10" : null,
    points,
    chart_note: `演示数据 · ${name}`,
  };
}
