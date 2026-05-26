"use client";

import {
  fetchPortfolioTransactions,
  fetchTrStatus,
  formatCurrency,
  formatDate,
  formatNumber,
  formatQuantity,
  importPortfolioCsv,
  trLoginComplete,
  trLoginInit,
  trLoginResend,
  trSync,
} from "@/lib/api";
import { usePrivacyMode } from "@/contexts/PrivacyModeContext";
import { maskPhone } from "@/lib/privacy-store";
import type { PortfolioTransaction, TrStatus } from "@/lib/types";
import { CheckCircle, LineChart, RefreshCw, Upload, X, XCircle } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

interface Props {
  onSuccess: () => void;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  hideTrigger?: boolean;
}

type Tab = "sync" | "csv" | "history";

const TX_TYPE_LABELS: Record<string, string> = {
  buy: "买入",
  sell: "卖出",
  dividend: "分红",
  tax_refund: "退税/免税",
  deposit: "入金",
  withdrawal: "出金",
  interest: "利息",
};

export default function TradeRepublicManager({
  onSuccess,
  open: controlledOpen,
  onOpenChange,
  hideTrigger = false,
}: Props) {
  const { enabled: privacyMode } = usePrivacyMode();
  const [internalOpen, setInternalOpen] = useState(false);
  const open = controlledOpen ?? internalOpen;
  const setOpen = onOpenChange ?? setInternalOpen;

  const [tab, setTab] = useState<Tab>("sync");
  const [loading, setLoading] = useState(false);
  const [status, setStatus] = useState<TrStatus | null>(null);
  const [needsCode, setNeedsCode] = useState(false);
  const [countdown, setCountdown] = useState(0);
  const [code, setCode] = useState("");
  const [transactions, setTransactions] = useState<PortfolioTransaction[]>([]);

  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [rateLimitUntil, setRateLimitUntil] = useState(0);

  const rateLimited = rateLimitUntil > Date.now();

  const loadStatus = useCallback(async () => {
    const st = await fetchTrStatus();
    setStatus(st);
  }, []);

  const loadTransactions = useCallback(async () => {
    const txs = await fetchPortfolioTransactions();
    setTransactions(txs);
  }, []);

  useEffect(() => {
    if (open) {
      loadStatus().catch(() => setStatus(null));
      loadTransactions().catch(() => setTransactions([]));
    }
  }, [open, loadStatus, loadTransactions]);

  const handleConnect = async () => {
    if (!status?.configured) {
      alert("请先在「集成设置」页配置 TR 手机号与 PIN");
      return;
    }
    if (rateLimited) {
      const sec = Math.ceil((rateLimitUntil - Date.now()) / 1000);
      alert(`请等待 ${sec} 秒后再发起连接，避免触发 Trade Republic 限流`);
      return;
    }
    setLoading(true);
    setNeedsCode(false);
    try {
      const result = await trLoginInit();
      if (result.connected) {
        await loadStatus();
        await trSync();
        onSuccess();
        alert("已连接 Trade Republic 并完成同步");
      } else {
        setNeedsCode(true);
        setCountdown(result.countdown || 30);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "连接失败";
      if (msg.includes("429") || msg.includes("过于频繁") || msg.includes("等待")) {
        setRateLimitUntil(Date.now() + 60_000);
      }
      alert(msg);
    } finally {
      setLoading(false);
    }
  };

  const handleSubmitCode = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!code.trim()) return;
    setLoading(true);
    try {
      await trLoginComplete(code.trim());
      setNeedsCode(false);
      setCode("");
      await loadStatus();
      await trSync();
      onSuccess();
      alert("验证成功，持仓已同步");
    } catch (err) {
      alert(err instanceof Error ? err.message : "验证失败");
    } finally {
      setLoading(false);
    }
  };

  const handleResendSms = async () => {
    setLoading(true);
    try {
      const result = await trLoginResend();
      if (result.countdown) {
        setCountdown(result.countdown);
      }
      alert(result.message || "SMS 验证码已发送");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "发送失败";
      if (msg.includes("429") || msg.includes("过于频繁") || msg.includes("等待")) {
        setRateLimitUntil(Date.now() + 60_000);
      }
      alert(msg);
    } finally {
      setLoading(false);
    }
  };

  const handleImportCsv = async () => {
    if (!csvFile) {
      alert("请先选择 TR 官方 Transaction export.csv");
      return;
    }
    setLoading(true);
    try {
      const result = await importPortfolioCsv(csvFile);
      await loadTransactions();
      onSuccess();
      const errHint =
        result.errors.length > 0 ? `\n警告 ${result.errors.length} 条，见控制台。` : "";
      alert(
        `官方 CSV 导入完成：新增 ${result.imported} 条，跳过 ${result.skipped} 条。${errHint}`
      );
      setCsvFile(null);
      setTab("history");
    } catch (err) {
      alert(err instanceof Error ? err.message : "CSV 导入失败");
    } finally {
      setLoading(false);
    }
  };

  const handleSyncNow = async () => {
    setLoading(true);
    try {
      const result = await trSync();
      if (result.success) {
        await loadStatus();
        await loadTransactions();
        onSuccess();
        alert(result.message || "同步成功");
      } else {
        alert(result.message);
      }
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
        className="flex items-center gap-2 px-4 py-2 bg-gray-900 text-white rounded-lg hover:bg-gray-800 transition-colors text-sm font-medium"
      >
        <LineChart className="w-4 h-4" />
        管理 Trade Republic
      </button>
    );
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-2xl max-h-[90vh] overflow-hidden flex flex-col">
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-100">
          <div>
            <h2 className="text-lg font-semibold text-gray-900">Trade Republic</h2>
            <p className="text-xs text-gray-400 mt-0.5">
              持仓 API 同步 + 官方 CSV 交易历史
            </p>
          </div>
          <button onClick={() => setOpen(false)} className="p-1 hover:bg-gray-100 rounded-lg">
            <X className="w-5 h-5 text-gray-500" />
          </button>
        </div>

        <div className="flex border-b border-gray-100 px-6">
          <button
            type="button"
            onClick={() => setTab("sync")}
            className={`px-4 py-3 text-sm font-medium border-b-2 -mb-px ${
              tab === "sync"
                ? "border-primary-600 text-primary-600"
                : "border-transparent text-gray-500 hover:text-gray-700"
            }`}
          >
            API 同步
          </button>
          <button
            type="button"
            onClick={() => setTab("csv")}
            className={`px-4 py-3 text-sm font-medium border-b-2 -mb-px ${
              tab === "csv"
                ? "border-primary-600 text-primary-600"
                : "border-transparent text-gray-500 hover:text-gray-700"
            }`}
          >
            官方 CSV
          </button>
          <button
            type="button"
            onClick={() => setTab("history")}
            className={`px-4 py-3 text-sm font-medium border-b-2 -mb-px ${
              tab === "history"
                ? "border-primary-600 text-primary-600"
                : "border-transparent text-gray-500 hover:text-gray-700"
            }`}
          >
            交易历史 {transactions.length > 0 ? `(${transactions.length})` : ""}
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-5">
          {tab === "sync" && (
            <>
              {status && (
                <div
                  className={`p-4 rounded-xl flex items-start gap-3 ${
                    status.connected ? "bg-green-50" : "bg-amber-50"
                  }`}
                >
                  {status.connected ? (
                    <CheckCircle className="w-5 h-5 text-green-600 shrink-0 mt-0.5" />
                  ) : (
                    <XCircle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
                  )}
                  <div>
                    <p className="text-sm font-medium text-gray-900">
                      {status.connected ? "已连接" : "未连接"}
                      {status.phone_masked &&
                        ` · ${privacyMode ? maskPhone() : status.phone_masked}`}
                    </p>
                    <p className="text-xs text-gray-600 mt-0.5">{status.message}</p>
                    {status.connected && status.auto_sync_hours ? (
                      <p className="text-xs text-gray-500 mt-1">
                        定时同步：每 {formatNumber(status.auto_sync_hours)} 小时
                      </p>
                    ) : null}
                  </div>
                </div>
              )}

              {!status?.configured && (
                <div className="text-sm text-amber-700 bg-amber-50 border border-amber-100 rounded-lg p-4 space-y-2">
                  <p className="font-medium">尚未检测到 TR 配置</p>
                  <p>
                    请编辑 <code className="text-xs bg-white px-1 rounded">backend/.env</code>，填写
                    <code className="text-xs bg-white px-1 rounded">TR_PHONE</code> 和{" "}
                    <code className="text-xs bg-white px-1 rounded">TR_PIN</code>，保存后重新运行 start.bat。
                  </p>
                </div>
              )}

              {!needsCode ? (
                <div className="flex flex-wrap gap-3">
                  <button
                    onClick={handleConnect}
                    disabled={loading || rateLimited}
                    className="px-4 py-2 bg-gray-900 text-white rounded-lg text-sm font-medium disabled:opacity-50"
                  >
                    {loading
                      ? "连接中..."
                      : rateLimited
                        ? `请稍候 (${Math.ceil((rateLimitUntil - Date.now()) / 1000)}s)`
                        : status?.connected
                          ? "重新验证"
                          : "连接 Trade Republic"}
                  </button>
                  {rateLimited && (
                    <p className="text-xs text-amber-600 w-full">
                      Trade Republic 登录限流中，请等待 5–15 分钟后再试，勿重复点击。
                    </p>
                  )}
                  {status?.connected && (
                    <button
                      onClick={handleSyncNow}
                      disabled={loading}
                      className="flex items-center gap-2 px-4 py-2 bg-primary-600 text-white rounded-lg text-sm font-medium disabled:opacity-50"
                    >
                      <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
                      立即同步
                    </button>
                  )}
                </div>
              ) : (
                <form onSubmit={handleSubmitCode} className="space-y-3">
                  <p className="text-sm text-gray-600">
                    Trade Republic App 会收到推送验证码（约 {countdown} 秒内有效）。
                  </p>
                  <input
                    type="text"
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    placeholder="输入 App 或 SMS 验证码"
                    className="w-full rounded-lg border-gray-300 text-sm"
                    autoFocus
                  />
                  <div className="flex gap-2">
                    <button
                      type="submit"
                      disabled={loading || !code.trim()}
                      className="px-4 py-2 bg-gray-900 text-white rounded-lg text-sm disabled:opacity-50"
                    >
                      确认验证
                    </button>
                    <button
                      type="button"
                      onClick={handleResendSms}
                      disabled={loading}
                      className="px-4 py-2 bg-gray-100 text-gray-700 rounded-lg text-sm"
                    >
                      发送 SMS
                    </button>
                  </div>
                </form>
              )}

              <div className="text-xs text-gray-500 bg-gray-50 rounded-lg p-4 space-y-1.5">
                <p className="font-medium text-gray-600">数据源分工</p>
                <p>· 「立即同步」仅更新<strong>持仓与现金</strong>（pytr API）</p>
                <p>· <strong>交易历史</strong>请在「官方 CSV」页导入 App 导出的 Transaction export.csv</p>
                <p>· 官方 CSV 含 asset_class、TAX_OPTIMIZATION（€1,000 免税额退税），可对齐税单</p>
                <p>· 手机号与 PIN 在「集成设置」页配置</p>
              </div>
            </>
          )}

          {tab === "csv" && (
            <>
              <div className="text-sm text-gray-700 bg-blue-50 border border-blue-100 rounded-xl p-4 space-y-3">
                <p className="font-medium text-gray-900">如何从 TR App 下载官方 CSV</p>
                <ol className="text-xs text-gray-600 space-y-1.5 list-decimal list-inside">
                  <li>打开 Trade Republic App，点击右上角<strong>头像</strong>进入个人资料</li>
                  <li>找到 <strong>Kontoauszüge</strong>（账户对账单）区域</li>
                  <li>点击 <strong>Transaktionsexport</strong>（交易导出）</li>
                  <li>选择起止日期（建议从开户日选到今天，导出全部记录）</li>
                  <li>生成并下载 CSV（文件名通常为 <code className="bg-white px-1 rounded">Transaction export.csv</code>）</li>
                </ol>
                <p className="text-xs text-gray-500">
                  该 CSV 含 transaction_id、asset_class（STOCK/FUND）、每笔 tax 及 Tax Optimisation 退税行，与德国税单口径一致。
                </p>
              </div>

              <div className="space-y-3">
                <label className="block">
                  <span className="text-sm font-medium text-gray-700">选择 CSV 文件</span>
                  <input
                    type="file"
                    accept=".csv,text/csv"
                    className="mt-2 block w-full text-sm text-gray-600 file:mr-4 file:py-2 file:px-4 file:rounded-lg file:border-0 file:bg-gray-100 file:text-gray-700 hover:file:bg-gray-200"
                    onChange={(e) => setCsvFile(e.target.files?.[0] ?? null)}
                  />
                </label>
                {csvFile ? (
                  <p className="text-xs text-gray-500">已选：{csvFile.name}</p>
                ) : null}
                <button
                  type="button"
                  onClick={handleImportCsv}
                  disabled={loading || !csvFile}
                  className="flex items-center gap-2 px-4 py-2 bg-primary-600 text-white rounded-lg text-sm font-medium disabled:opacity-50"
                >
                  <Upload className="w-4 h-4" />
                  {loading ? "导入中..." : "导入官方 CSV（覆盖交易历史）"}
                </button>
              </div>

              <div className="text-xs text-gray-500 bg-amber-50 border border-amber-100 rounded-lg p-4 space-y-1">
                <p className="font-medium text-amber-800">注意</p>
                <p>· 导入会<strong>全量替换</strong>现有 TR 交易记录，不会改动持仓（持仓仍来自 API 同步）</p>
                <p>· 有新交易时，重新从 App 导出 CSV 并再次导入即可</p>
                <p>· 不要用顶栏「同步」覆盖交易——pytr timeline 不完整且缺少 TAX_OPTIMIZATION</p>
              </div>
            </>
          )}

          {tab === "history" && (
            <>
              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={() => loadTransactions()}
                  disabled={loading}
                  className="px-4 py-2 bg-gray-900 text-white rounded-lg text-sm font-medium disabled:opacity-50"
                >
                  刷新列表
                </button>
                <button
                  type="button"
                  onClick={handleSyncNow}
                  disabled={loading}
                  className="px-4 py-2 bg-gray-100 text-gray-700 rounded-lg text-sm disabled:opacity-50"
                >
                  仅同步持仓（API）
                </button>
              </div>

              <div className="text-xs text-gray-500 bg-gray-50 rounded-lg p-4 space-y-1">
                <p>· 交易记录来自官方 CSV 导入（推荐）或 pytr timeline（不完整）</p>
                <p>· 数据不对时，请重新从 App 导出 CSV 并在「官方 CSV」页导入</p>
              </div>

              {transactions.length === 0 ? (
                <p className="text-sm text-gray-500 text-center py-8">
                  暂无交易记录。请先连接 Trade Republic 并点击「同步」。
                </p>
              ) : (
                <div className="overflow-x-auto border border-gray-100 rounded-xl">
                  <table className="w-full text-xs">
                    <thead className="bg-gray-50">
                      <tr>
                        <th className="text-left py-2 px-3 font-medium text-gray-500">日期</th>
                        <th className="text-left py-2 px-3 font-medium text-gray-500">类型</th>
                        <th className="text-left py-2 px-3 font-medium text-gray-500">名称</th>
                        <th className="text-left py-2 px-3 font-medium text-gray-500">ISIN</th>
                        <th className="text-right py-2 px-3 font-medium text-gray-500">数量</th>
                        <th className="text-right py-2 px-3 font-medium text-gray-500">单价</th>
                        <th className="text-right py-2 px-3 font-medium text-gray-500">金额</th>
                      </tr>
                    </thead>
                    <tbody>
                      {transactions.map((tx) => (
                        <tr key={tx.id} className="border-t border-gray-50 hover:bg-gray-50">
                          <td className="py-2 px-3 text-gray-600 whitespace-nowrap">
                            {formatDate(tx.executed_at)}
                          </td>
                          <td className="py-2 px-3">
                            <span
                              className={
                                tx.transaction_type === "buy" || tx.transaction_type === "tax_refund"
                                  ? "text-green-700"
                                  : tx.transaction_type === "sell"
                                    ? "text-red-700"
                                    : "text-gray-700"
                              }
                            >
                              {TX_TYPE_LABELS[tx.transaction_type] ?? tx.transaction_type}
                            </span>
                          </td>
                          <td className="py-2 px-3 text-gray-900 max-w-[140px] truncate">
                            {tx.name}
                          </td>
                          <td className="py-2 px-3 text-gray-500 font-mono">{tx.symbol}</td>
                          <td className="py-2 px-3 text-right text-gray-700">{formatQuantity(tx.quantity)}</td>
                          <td className="py-2 px-3 text-right text-gray-700">{formatCurrency(tx.price, tx.currency)}</td>
                          <td className="py-2 px-3 text-right font-medium text-gray-900">
                            {formatCurrency(tx.total_amount, tx.currency)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
