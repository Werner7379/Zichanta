import { TrDateRangeProvider } from "@/contexts/TrDateRangeContext";

export default function TrLayout({ children }: { children: React.ReactNode }) {
  return <TrDateRangeProvider>{children}</TrDateRangeProvider>;
}
