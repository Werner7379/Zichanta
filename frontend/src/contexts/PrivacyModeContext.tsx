"use client";

import {
  getPrivacyMode,
  initPrivacyMode,
  setPrivacyMode,
  subscribePrivacyMode,
} from "@/lib/privacy-store";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

interface PrivacyModeContextValue {
  enabled: boolean;
  toggle: () => void;
  setEnabled: (value: boolean) => void;
}

const PrivacyModeContext = createContext<PrivacyModeContextValue | null>(null);

export function PrivacyModeProvider({ children }: { children: ReactNode }) {
  const [enabled, setEnabledState] = useState(false);

  useEffect(() => {
    const initial = initPrivacyMode();
    setEnabledState(initial);
    document.documentElement.dataset.privacyMode = initial ? "true" : "false";
    return subscribePrivacyMode(() => {
      setEnabledState(getPrivacyMode());
    });
  }, []);

  const setEnabled = useCallback((value: boolean) => {
    setPrivacyMode(value);
  }, []);

  const toggle = useCallback(() => {
    setPrivacyMode(!getPrivacyMode());
  }, []);

  const value = useMemo(
    () => ({ enabled, toggle, setEnabled }),
    [enabled, toggle, setEnabled]
  );

  return (
    <PrivacyModeContext.Provider value={value}>{children}</PrivacyModeContext.Provider>
  );
}

export function usePrivacyMode(): PrivacyModeContextValue {
  const ctx = useContext(PrivacyModeContext);
  if (!ctx) {
    throw new Error("usePrivacyMode must be used within PrivacyModeProvider");
  }
  return ctx;
}
