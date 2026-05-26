"use client";

import { formatDate } from "@/lib/api";
import type { SourceSyncStatus } from "@/lib/types";
import { CheckCircle, Clock, RefreshCw, XCircle } from "lucide-react";

interface Props {
  statuses: SourceSyncStatus[];
  onSync: (source: string) => void;
  syncing: string | null;
}

function StatusIcon({ status }: { status: string }) {
  if (status === "成功") return <CheckCircle className="w-4 h-4 text-green-500" />;
  if (status === "失败") return <XCircle className="w-4 h-4 text-red-500" />;
  return <Clock className="w-4 h-4 text-gray-400" />;
}

export default function SyncStatusPanel({ statuses, onSync, syncing }: Props) {
  return (
    <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6">
      <h2 className="text-lg font-semibold text-gray-900 mb-4">数据源同步状态</h2>

      <div className="space-y-3">
        {statuses.map((s) => (
          <div
            key={s.source}
            className="flex items-center justify-between py-2 border-b border-gray-50 last:border-0"
          >
            <div className="flex items-center gap-3 min-w-0">
              <StatusIcon status={s.status} />
              <div className="min-w-0">
                <p className="text-sm font-medium text-gray-700">
                  {s.source_label}
                </p>
                <p className="text-xs text-gray-400">
                  {s.last_success_at
                    ? `最后成功: ${formatDate(s.last_success_at)}`
                    : "尚未同步"}
                </p>
                {s.source === "deutsche_bank" && s.status !== "成功" && (
                  <p className="text-xs text-amber-600 mt-0.5">
                    点「管理德意志银行」录入余额或导入网银 CSV
                  </p>
                )}
                {s.source === "trade_republic" && s.status !== "成功" && (
                  <p className="text-xs text-amber-600 mt-0.5">
                    请确认 .env 已配置 TR_PHONE/TR_PIN 并重启后端，再点「管理 Trade Republic」完成 App 验证
                  </p>
                )}
                {s.source === "paypal" && s.status === "失败" && (
                  <p className="text-xs text-amber-600 mt-0.5 leading-relaxed">
                    在 developer.paypal.com 勾选 Transaction Search，并配置 Live 凭证（PAYPAL_MODE=live）。
                    同步时会自动写入交易历史；余额为 0 也可拉取历史交易。
                  </p>
                )}
                {s.error_message && (
                  <p
                    className={`text-xs text-red-500 mt-0.5 ${
                      s.source === "paypal" ? "whitespace-normal break-words" : "truncate"
                    }`}
                  >
                    {s.error_message}
                  </p>
                )}
              </div>
            </div>
            <button
              onClick={() => onSync(s.source)}
              disabled={syncing === s.source}
              className="p-1.5 rounded-lg hover:bg-gray-100 transition-colors disabled:opacity-50 shrink-0"
              title={`同步 ${s.source_label}`}
            >
                <RefreshCw
                  className={`w-4 h-4 text-gray-500 ${
                    syncing === s.source ? "animate-spin" : ""
                  }`}
                />
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
