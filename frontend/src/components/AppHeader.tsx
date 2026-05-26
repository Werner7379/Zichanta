"use client";

import { syncAll } from "@/lib/api";
import { useAppRefreshNotify } from "@/contexts/AppRefreshContext";
import { usePrivacyMode } from "@/contexts/PrivacyModeContext";
import CategoryManager from "@/components/CategoryManager";
import DeutscheBankManager from "@/components/DeutscheBankManager";
import PayPalManager from "@/components/PayPalManager";
import TradeRepublicManager from "@/components/TradeRepublicManager";
import {
  BarChart3,
  Building2,
  ChevronDown,
  Eye,
  EyeOff,
  Landmark,
  LayoutDashboard,
  LineChart,
  RefreshCw,
  Settings,
  TowerControl,
  Wallet,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

const NAV_ITEMS = [
  { path: "/", label: "首页", icon: TowerControl },
  { path: "/analysis", label: "资产分析", icon: BarChart3 },
  { path: "/tr/overview", label: "TR 投资", icon: LineChart },
  { path: "/tr/dashboard", label: "看板", icon: LayoutDashboard },
  { path: "/tr/companies", label: "历史投资回顾", icon: Building2 },
] as const;

function NavLink({
  href,
  label,
  icon: Icon,
  active,
}: {
  href: string;
  label: string;
  icon: typeof TowerControl;
  active: boolean;
}) {
  return (
    <Link
      href={href}
      className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium transition-colors ${
        active
          ? "bg-gray-900 text-white"
          : "text-gray-600 hover:bg-gray-100 hover:text-gray-900"
      }`}
    >
      <Icon className="w-4 h-4 shrink-0" />
      <span className="hidden sm:inline">{label}</span>
    </Link>
  );
}

export default function AppHeader() {
  const pathname = usePathname();
  const isDemo = pathname.startsWith("/demo");
  const base = isDemo ? "/demo" : "";
  const nav = useMemo(
    () =>
      NAV_ITEMS.map((item) => ({
        ...item,
        href: item.path === "/" ? base || "/" : `${base}${item.path}`,
      })),
    [base]
  );
  const notifyRefresh = useAppRefreshNotify();
  const { enabled: privacyMode, toggle: togglePrivacyMode } = usePrivacyMode();
  const [syncing, setSyncing] = useState(false);
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const [dbOpen, setDbOpen] = useState(false);
  const [trOpen, setTrOpen] = useState(false);
  const [paypalOpen, setPaypalOpen] = useState(false);
  const [categoryOpen, setCategoryOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  const onSyncSuccess = useCallback(() => {
    notifyRefresh();
  }, [notifyRefresh]);

  const handleSyncAll = async () => {
    setSyncing(true);
    try {
      await syncAll();
      onSyncSuccess();
    } catch (err) {
      alert(err instanceof Error ? err.message : "同步失败");
    } finally {
      setSyncing(false);
    }
  };

  useEffect(() => {
    const onClick = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setSourcesOpen(false);
      }
    };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, []);

  const openSource = useCallback((which: "db" | "tr" | "paypal" | "category") => {
    setSourcesOpen(false);
    setDbOpen(which === "db");
    setTrOpen(which === "tr");
    setPaypalOpen(which === "paypal");
    setCategoryOpen(which === "category");
  }, []);

  useEffect(() => {
    const handler = (e: Event) => {
      const detail = (e as CustomEvent<string>).detail;
      if (detail === "db" || detail === "tr" || detail === "paypal" || detail === "category") {
        openSource(detail);
      }
    };
    window.addEventListener("open-data-source", handler);
    return () => window.removeEventListener("open-data-source", handler);
  }, [openSource]);

  return (
    <>
      {privacyMode && (
        <div className="bg-amber-50 border-b border-amber-100 text-amber-800 text-xs text-center py-1.5 px-4">
          隐私模式已开启 · 金额与密钥仅显示占位符，不影响实际数据与保存
        </div>
      )}
      <header className="bg-white border-b border-gray-100 sticky top-0 z-30">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex items-center justify-between h-14 gap-4">
            {/* 品牌 */}
            <Link href={base || "/"} className="flex items-center gap-2.5 shrink-0">
              <div className={`p-1.5 rounded-lg ${isDemo ? "bg-amber-500" : "bg-primary-600"}`}>
                <TowerControl className="w-5 h-5 text-white" />
              </div>
              <span className="font-bold text-gray-900 hidden sm:block">
                资产塔{isDemo ? " · 演示" : ""}
              </span>
            </Link>

            {/* 主导航 */}
            <nav className="flex items-center gap-1 overflow-x-auto">
              {nav.map(({ href, label, icon }) => (
                <NavLink
                  key={href}
                  href={href}
                  label={label}
                  icon={icon}
                  active={
                    href === (base || "/")
                      ? pathname === href
                      : pathname === href || pathname.startsWith(`${href}/`)
                  }
                />
              ))}
            </nav>

            {/* 右侧操作 */}
            <div className="flex items-center gap-2 shrink-0">
              {!isDemo && (
              <div className="relative" ref={menuRef}>
                <button
                  type="button"
                  onClick={() => setSourcesOpen((v) => !v)}
                  className="flex items-center gap-1 px-3 py-1.5 text-sm text-gray-700 border border-gray-200 rounded-lg hover:bg-gray-50"
                >
                  <Wallet className="w-4 h-4" />
                  <span className="hidden sm:inline">数据源</span>
                  <ChevronDown className="w-3.5 h-3.5 text-gray-400" />
                </button>
                {sourcesOpen && (
                  <div className="absolute right-0 mt-1 w-48 bg-white border border-gray-100 rounded-xl shadow-lg py-1 z-40">
                    <button
                      type="button"
                      className="w-full text-left px-4 py-2 text-sm text-gray-700 hover:bg-gray-50 flex items-center gap-2"
                      onClick={() => openSource("db")}
                    >
                      <Landmark className="w-4 h-4 text-gray-400" />
                      德意志银行
                    </button>
                    <button
                      type="button"
                      className="w-full text-left px-4 py-2 text-sm text-gray-700 hover:bg-gray-50 flex items-center gap-2"
                      onClick={() => openSource("tr")}
                    >
                      <LineChart className="w-4 h-4 text-gray-400" />
                      Trade Republic
                    </button>
                    <button
                      type="button"
                      className="w-full text-left px-4 py-2 text-sm text-gray-700 hover:bg-gray-50 flex items-center gap-2"
                      onClick={() => openSource("paypal")}
                    >
                      <Wallet className="w-4 h-4 text-gray-400" />
                      PayPal
                    </button>
                    <button
                      type="button"
                      className="w-full text-left px-4 py-2 text-sm text-gray-700 hover:bg-gray-50 flex items-center gap-2"
                      onClick={() => openSource("category")}
                    >
                      <Building2 className="w-4 h-4 text-gray-400" />
                      自定义类目
                    </button>
                  </div>
                )}
              </div>
              )}

              {!isDemo && (
              <Link
                href="/demo"
                className="hidden md:inline-flex items-center px-3 py-1.5 text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg hover:bg-amber-100"
              >
                演示模式
              </Link>
              )}

              <button
                type="button"
                onClick={togglePrivacyMode}
                className={`p-2 rounded-lg border transition-colors ${
                  privacyMode
                    ? "bg-amber-50 text-amber-700 border-amber-200"
                    : "border-gray-200 text-gray-600 hover:bg-gray-50"
                }`}
                title={privacyMode ? "关闭隐私模式" : "开启隐私模式（演示/防窥屏）"}
                aria-pressed={privacyMode}
              >
                {privacyMode ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>

              <Link
                href={isDemo ? "/demo/settings" : "/settings"}
                className={`p-2 rounded-lg border transition-colors ${
                  pathname.endsWith("/settings")
                    ? "bg-gray-900 text-white border-gray-900"
                    : "border-gray-200 text-gray-600 hover:bg-gray-50"
                }`}
                title={isDemo ? "演示设置（只读）" : "集成设置"}
              >
                <Settings className="w-4 h-4" />
              </Link>

              <button
                type="button"
                onClick={handleSyncAll}
                disabled={syncing}
                className="flex items-center gap-1.5 px-3 py-1.5 bg-gray-900 text-white rounded-lg text-sm font-medium hover:bg-gray-800 disabled:opacity-50"
              >
                <RefreshCw className={`w-4 h-4 ${syncing ? "animate-spin" : ""}`} />
                <span className="hidden sm:inline">{isDemo ? "模拟同步" : "同步"}</span>
              </button>
            </div>
          </div>
        </div>
      </header>

      {!isDemo && (
      <>
      <DeutscheBankManager hideTrigger onSuccess={onSyncSuccess} open={dbOpen} onOpenChange={setDbOpen} />
      <TradeRepublicManager hideTrigger onSuccess={onSyncSuccess} open={trOpen} onOpenChange={setTrOpen} />
      <PayPalManager hideTrigger onSuccess={onSyncSuccess} open={paypalOpen} onOpenChange={setPaypalOpen} />
      <CategoryManager hideTrigger onSuccess={onSyncSuccess} open={categoryOpen} onOpenChange={setCategoryOpen} />
      </>
      )}
    </>
  );
}
