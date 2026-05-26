"use client";

import { setDemoMode } from "@/demo/demo-mode";
import Link from "next/link";
import { useEffect } from "react";

export default function DemoLayout({ children }: { children: React.ReactNode }) {
  useEffect(() => {
    setDemoMode(true);
    return () => setDemoMode(false);
  }, []);

  return (
    <>
      <div className="bg-amber-500 text-amber-950 text-center text-sm py-2 px-4 flex flex-wrap items-center justify-center gap-x-3 gap-y-1">
        <span className="font-medium">演示模式</span>
        <span className="opacity-90">全部为虚构数据，仅用于界面展示，不会连接真实账户</span>
        <Link href="/" className="underline font-medium hover:text-amber-900">
          退出演示 →
        </Link>
      </div>
      {children}
    </>
  );
}
