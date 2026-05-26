"use client";

import { usePathname } from "next/navigation";

/** 演示路由前缀：/demo 下为 "/demo"，否则为空字符串 */
export function useAppBasePath(): string {
  const pathname = usePathname();
  return pathname.startsWith("/demo") ? "/demo" : "";
}
