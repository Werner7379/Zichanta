/** 演示模式下拦截 API 请求，返回 fixtures */

import type { TrChartRange } from "@/lib/types";
import { buildDemoChart } from "./chart-utils";
import {
  DEMO_BASE_PRICES,
  DEMO_COMPANIES,
  DEMO_DASHBOARD,
  DEMO_DATE_BOUNDS,
  DEMO_MARKET_SEARCH,
  DEMO_TIMING_REVIEW,
  DEMO_TR_DASHBOARD,
  DEMO_TR_OVERVIEW,
  DEMO_TRANSACTIONS,
  DEMO_WATCHLIST,
  getDemoCompanyDetail,
} from "./fixtures";

function parsePath(path: string): { pathname: string; search: URLSearchParams } {
  const q = path.indexOf("?");
  if (q === -1) return { pathname: path, search: new URLSearchParams() };
  return {
    pathname: path.slice(0, q),
    search: new URLSearchParams(path.slice(q + 1)),
  };
}

export async function demoRequest<T>(path: string, options?: RequestInit): Promise<T> {
  await delay(120);
  const method = (options?.method ?? "GET").toUpperCase();
  const { pathname, search } = parsePath(path);

  if (method === "GET" && pathname === "/api/v1/dashboard") {
    return structuredClone(DEMO_DASHBOARD) as T;
  }

  if (method === "GET" && pathname === "/api/v1/portfolio/date-bounds") {
    return structuredClone(DEMO_DATE_BOUNDS) as T;
  }

  if (method === "GET" && pathname === "/api/v1/portfolio/overview") {
    return structuredClone(DEMO_TR_OVERVIEW) as T;
  }

  if (method === "GET" && pathname === "/api/v1/portfolio/companies") {
    return structuredClone(DEMO_COMPANIES) as T;
  }

  if (method === "GET" && pathname === "/api/v1/portfolio/timing-review") {
    return structuredClone(DEMO_TIMING_REVIEW) as T;
  }

  const companyMatch = pathname.match(/^\/api\/v1\/portfolio\/companies\/([^/]+)$/);
  if (method === "GET" && companyMatch) {
    const detail = getDemoCompanyDetail(decodeURIComponent(companyMatch[1]));
    if (!detail) throw new Error("演示数据：未找到该标的");
    return structuredClone(detail) as T;
  }

  if (method === "GET" && pathname === "/api/v1/portfolio/tr-dashboard") {
    return structuredClone(DEMO_TR_DASHBOARD) as T;
  }

  if (method === "GET" && pathname === "/api/v1/portfolio/tr-watchlist") {
    return structuredClone(DEMO_WATCHLIST) as T;
  }

  const chartMatch = pathname.match(/^\/api\/v1\/portfolio\/instruments\/([^/]+)\/chart$/);
  if (method === "GET" && chartMatch) {
    const symbol = decodeURIComponent(chartMatch[1]).toUpperCase();
    const range = (search.get("range") ?? "1m") as TrChartRange;
    const base = DEMO_BASE_PRICES[symbol] ?? 100;
    const name =
      DEMO_COMPANIES.find((c) => c.symbol === symbol)?.name ??
      DEMO_TR_DASHBOARD.watchlist.find((w) => w.symbol === symbol)?.name ??
      symbol;
    return buildDemoChart(symbol, name, range, base) as T;
  }

  if (method === "GET" && pathname === "/api/v1/portfolio/market/search") {
    const q = (search.get("q") ?? "").toLowerCase();
    const filtered = DEMO_MARKET_SEARCH.filter(
      (r) =>
        r.symbol.toLowerCase().includes(q) ||
        r.name.toLowerCase().includes(q)
    );
    return filtered as T;
  }

  if (method === "GET" && pathname.startsWith("/api/v1/transactions")) {
    const source = search.get("source");
    const rows = source
      ? DEMO_TRANSACTIONS.filter((t) => t.source === source)
      : DEMO_TRANSACTIONS;
    return structuredClone(rows) as T;
  }

  if (method === "GET" && pathname === "/api/v1/integrations/trade-republic/status") {
    return {
      configured: true,
      connected: true,
      phone_masked: "+49 ••• ••• 42",
      auto_sync_hours: 0,
      message: "演示模式（已连接）",
    } as T;
  }

  if (method === "GET" && pathname === "/api/v1/settings/integrations") {
    return {
      integrations: [],
      status: { trade_republic: true },
      updated_at: new Date().toISOString(),
    } as T;
  }

  if (method === "POST") {
    if (pathname.includes("/sync")) {
      return {
        source: "trade_republic",
        success: true,
        message: "演示模式：同步已模拟完成",
        assets_synced: 5,
      } as T;
    }
    if (pathname === "/api/v1/portfolio/tr-watchlist") {
      return structuredClone(DEMO_WATCHLIST) as T;
    }
  }

  if (method === "DELETE" && pathname.startsWith("/api/v1/portfolio/tr-watchlist/")) {
    return structuredClone(DEMO_WATCHLIST) as T;
  }

  throw new Error(`演示模式暂未模拟：${method} ${pathname}`);
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export async function demoSyncAll() {
  await delay(400);
  return [
    {
      source: "trade_republic" as const,
      success: true,
      message: "演示：TR 已同步",
      assets_synced: 5,
    },
    {
      source: "deutsche_bank" as const,
      success: true,
      message: "演示：德银已同步",
      assets_synced: 2,
    },
  ];
}

export async function demoSyncSource(source: string) {
  await delay(300);
  return {
    source: source as "trade_republic",
    success: true,
    message: "演示模式：同步完成",
    assets_synced: 3,
  };
}
