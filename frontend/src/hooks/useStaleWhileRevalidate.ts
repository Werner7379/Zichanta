"use client";

import { useCallback, useEffect, useRef, useState } from "react";

const CACHE_PREFIX = "swr:";

/** 同一页面 2 分钟内重复进入不自动重新拉取 */
export const SWR_MIN_REVALIDATE_MS = 2 * 60 * 1000;

interface CacheEnvelope<T> {
  data: T;
  fetchedAt: number;
}

function readCache<T>(key: string): CacheEnvelope<T> | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = sessionStorage.getItem(CACHE_PREFIX + key);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (
      parsed &&
      typeof parsed === "object" &&
      "data" in parsed &&
      "fetchedAt" in parsed
    ) {
      return parsed as CacheEnvelope<T>;
    }
    // 兼容旧格式（纯数据，无时间戳）
    return { data: parsed as T, fetchedAt: 0 };
  } catch {
    return null;
  }
}

function writeCache<T>(key: string, data: T): void {
  if (typeof window === "undefined") return;
  try {
    const envelope: CacheEnvelope<T> = { data, fetchedAt: Date.now() };
    sessionStorage.setItem(CACHE_PREFIX + key, JSON.stringify(envelope));
  } catch {
    // ignore quota / serialization errors
  }
}

function isCacheFresh(fetchedAt: number, minIntervalMs: number): boolean {
  return fetchedAt > 0 && Date.now() - fetchedAt < minIntervalMs;
}

export interface UseStaleWhileRevalidateOptions<T> {
  cacheKey: string;
  fetcher: () => Promise<T>;
  enabled?: boolean;
  /** 自动刷新最短间隔，默认 2 分钟 */
  minRevalidateMs?: number;
}

export interface UseStaleWhileRevalidateResult<T> {
  /** Cached or fresh data; null only before first successful load. */
  data: T | null;
  /** True when fetching and no data to show yet (initial load without cache). */
  isLoading: boolean;
  /** True while a fetch is in flight (including background revalidation). */
  isValidating: boolean;
  error: string | null;
  /** Re-run fetcher and update cache (始终拉取，不受 2 分钟限制). */
  refresh: () => Promise<void>;
  /** Replace displayed data and persist to session cache. */
  mutate: (next: T) => void;
}

export function useStaleWhileRevalidate<T>({
  cacheKey,
  fetcher,
  enabled = true,
  minRevalidateMs = SWR_MIN_REVALIDATE_MS,
}: UseStaleWhileRevalidateOptions<T>): UseStaleWhileRevalidateResult<T> {
  const [data, setData] = useState<T | null>(null);
  const [isValidating, setIsValidating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  const mutate = useCallback(
    (next: T) => {
      setData(next);
      writeCache(cacheKey, next);
      setError(null);
    },
    [cacheKey]
  );

  const refresh = useCallback(async () => {
    setIsValidating(true);
    setError(null);
    try {
      const fresh = await fetcherRef.current();
      mutate(fresh);
    } catch (e) {
      setError(e instanceof Error ? e.message : "加载失败");
    } finally {
      setIsValidating(false);
    }
  }, [mutate]);

  useEffect(() => {
    if (!enabled) return;

    const cached = readCache<T>(cacheKey);
    if (cached) {
      setData(cached.data);
    }
    setError(null);

    if (cached && isCacheFresh(cached.fetchedAt, minRevalidateMs)) {
      return;
    }

    void refresh();
  }, [cacheKey, enabled, minRevalidateMs, refresh]);

  const isLoading = data === null && isValidating;

  return { data, isLoading, isValidating, error, refresh, mutate };
}
