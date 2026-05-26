"use client";

import { useAppRefresh } from "@/contexts/AppRefreshContext";
import {
  QueryClient,
  QueryClientProvider,
  keepPreviousData,
  useQueryClient,
} from "@tanstack/react-query";
import { useState } from "react";

function TrRefreshBridge() {
  const queryClient = useQueryClient();
  useAppRefresh(async () => {
    await queryClient.invalidateQueries({ queryKey: ["tr"] });
  });
  return null;
}

export function QueryProvider({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 2 * 60 * 1000,
            gcTime: 30 * 60 * 1000,
            retry: 1,
            refetchOnWindowFocus: false,
            placeholderData: keepPreviousData,
          },
        },
      })
  );

  return (
    <QueryClientProvider client={queryClient}>
      <TrRefreshBridge />
      {children}
    </QueryClientProvider>
  );
}
