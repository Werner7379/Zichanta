"use client";

import { paypalStatus, paypalSync } from "@/lib/api";
import type { PayPalStatus } from "@/lib/types";
import { CheckCircle, RefreshCw, Settings, X, XCircle } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

interface Props {
  onSuccess: () => void;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  hideTrigger?: boolean;
}

export default function PayPalManager({
  onSuccess,
  open: controlledOpen,
  onOpenChange,
  hideTrigger = false,
}: Props) {
  const [internalOpen, setInternalOpen] = useState(false);
  const open = controlledOpen ?? internalOpen;
  const setOpen = onOpenChange ?? setInternalOpen;

  const [loading, setLoading] = useState(false);
  const [status, setStatus] = useState<PayPalStatus | null>(null);

  const loadStatus = useCallback(async () => {
    setStatus(await paypalStatus());
  }, []);

  useEffect(() => {
    if (open) {
      loadStatus().catch(() => setStatus(null));
    }
  }, [open, loadStatus]);

  const handleSync = async () => {
    if (!status?.configured) {
      alert("请先在「集成设置」页配置 PayPal Client ID 与 Secret");
      return;
    }
    setLoading(true);
    try {
      const result = await paypalSync();
      alert(result.message);
      await loadStatus();
      onSuccess();
    } catch (err) {
      alert(err instanceof Error ? err.message : "同步失败");
    } finally {
      setLoading(false);
    }
  };

  if (!open) {
    if (hideTrigger) return null;
    return (
      <button
        onClick={() => setOpen(true)}
        className="px-4 py-2 border border-gray-200 rounded-lg text-sm text-gray-700 hover:bg-gray-50"
      >
        PayPal
      </button>
    );
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40">
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-lg max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between p-5 border-b border-gray-100">
          <h2 className="text-lg font-semibold text-gray-900">PayPal</h2>
          <button onClick={() => setOpen(false)} className="p-2 rounded-lg hover:bg-gray-100">
            <X className="w-5 h-5 text-gray-500" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          {status ? (
            <div className="rounded-xl border border-gray-100 p-4 space-y-2 text-sm">
              <div className="flex items-center gap-2">
                {status.configured ? (
                  <CheckCircle className="w-4 h-4 text-green-600" />
                ) : (
                  <XCircle className="w-4 h-4 text-red-500" />
                )}
                <span>{status.configured ? "已配置 API 密钥" : "未配置 API 密钥"}</span>
              </div>
              <p className="text-gray-500">模式：{status.mode}</p>
              <p className="text-gray-500">交易记录：{status.transaction_count} 条</p>
              <p className="text-gray-600">{status.message}</p>
              {status.setup_guide && (
                <p className="text-xs text-amber-700 bg-amber-50 p-2 rounded-lg">{status.setup_guide}</p>
              )}
            </div>
          ) : (
            <p className="text-sm text-gray-400">加载状态中...</p>
          )}

          <div className="flex flex-wrap gap-2">
            <button
              onClick={handleSync}
              disabled={loading}
              className="flex items-center gap-2 px-4 py-2 bg-gray-900 text-white rounded-lg text-sm disabled:opacity-50"
            >
              <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
              同步 PayPal
            </button>
            <Link
              href="/settings"
              className="flex items-center gap-2 px-4 py-2 border border-gray-200 rounded-lg text-sm text-gray-700 hover:bg-gray-50"
              onClick={() => setOpen(false)}
            >
              <Settings className="w-4 h-4" />
              配置 API 密钥
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
