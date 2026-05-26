"use client";

import AppHeader from "@/components/AppHeader";
import { AppRefreshProvider } from "@/contexts/AppRefreshContext";
import { PrivacyModeProvider } from "@/contexts/PrivacyModeContext";
import { QueryProvider } from "@/contexts/QueryProvider";

export default function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <PrivacyModeProvider>
      <AppRefreshProvider>
        <QueryProvider>
          <AppHeader />
          {children}
        </QueryProvider>
      </AppRefreshProvider>
    </PrivacyModeProvider>
  );
}
