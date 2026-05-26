"use client";

import { createContext, useCallback, useContext, useEffect, useRef } from "react";

type RefreshFn = () => void | Promise<void>;

const AppRefreshContext = createContext<{
  register: (fn: RefreshFn) => () => void;
  notify: () => void;
} | null>(null);

export function AppRefreshProvider({ children }: { children: React.ReactNode }) {
  const listeners = useRef(new Set<RefreshFn>());

  const register = useCallback((fn: RefreshFn) => {
    listeners.current.add(fn);
    return () => listeners.current.delete(fn);
  }, []);

  const notify = useCallback(() => {
    for (const fn of listeners.current) {
      void fn();
    }
  }, []);

  return (
    <AppRefreshContext.Provider value={{ register, notify }}>
      {children}
    </AppRefreshContext.Provider>
  );
}

export function useAppRefresh(onRefresh: RefreshFn) {
  const ctx = useContext(AppRefreshContext);
  const fnRef = useRef(onRefresh);
  fnRef.current = onRefresh;

  useEffect(() => {
    if (!ctx) return;
    return ctx.register(() => fnRef.current());
  }, [ctx]);
}

export function useAppRefreshNotify() {
  return useContext(AppRefreshContext)?.notify ?? (() => {});
}
