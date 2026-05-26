"use client";

import {
  deutscheBankStatus,
  deutscheBankSync,
  fetchDeutscheBankAccounts,
  formatCurrency,
  formatDate,
  importDeutscheBankBalanceHistory,
  importDeutscheBankPdfBatch,
  importDeutscheBankUmsaetze,
  upsertDeutscheBankAccount,
} from "@/lib/api";
import type { DeutscheBankStatus, ManualAsset } from "@/lib/types";
import { Building2, FileText, FileUp, Plus, RefreshCw, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

interface Props {
  onSuccess: () => void;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  hideTrigger?: boolean;
}

export default function DeutscheBankManager({
  onSuccess,
  open: controlledOpen,
  onOpenChange,
  hideTrigger = false,
}: Props) {
  const [internalOpen, setInternalOpen] = useState(false);
  const open = controlledOpen ?? internalOpen;
  const setOpen = onOpenChange ?? setInternalOpen;

  const [loading, setLoading] = useState(false);
  const [status, setStatus] = useState<DeutscheBankStatus | null>(null);
  const [accounts, setAccounts] = useState<ManualAsset[]>([]);
  const [accountForm, setAccountForm] = useState({
    name: "Girokonto",
    value: "",
    currency: "EUR",
    note: "",
  });
  const pdfInputRef = useRef<HTMLInputElement>(null);
  const umsaetzeInputRef = useRef<HTMLInputElement>(null);
  const balanceInputRef = useRef<HTMLInputElement>(null);

  const loadStatus = useCallback(async () => {
    const [st, accs] = await Promise.all([
      deutscheBankStatus(),
      fetchDeutscheBankAccounts().catch(() => []),
    ]);
    setStatus(st);
    setAccounts(accs);
  }, []);

  useEffect(() => {
    if (open) {
      loadStatus().catch(() => setStatus(null));
    }
  }, [open, loadStatus]);

  const handleSaveAccount = async () => {
    const value = parseFloat(accountForm.value);
    if (!accountForm.name.trim() || Number.isNaN(value) || value <= 0) {
      alert("请填写账户名称和有效余额");
      return;
    }
    setLoading(true);
    try {
      await upsertDeutscheBankAccount({
        name: accountForm.name.trim(),
        value,
        currency: accountForm.currency,
        note: accountForm.note.trim() || undefined,
      });
      setAccountForm((f) => ({ ...f, value: "", note: "" }));
      await loadStatus();
      onSuccess();
    } catch (err) {
      alert(err instanceof Error ? err.message : "保存失败");
    } finally {
      setLoading(false);
    }
  };

  const handleSync = async () => {
    setLoading(true);
    try {
      const result = await deutscheBankSync();
      if (result.success) {
        await loadStatus();
        onSuccess();
      } else {
        alert(result.message);
      }
    } catch (err) {
      alert(err instanceof Error ? err.message : "同步失败");
    } finally {
      setLoading(false);
    }
  };

  const handleImportPdf = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const files = Array.from(fileList).filter((f) => f.name.toLowerCase().endsWith(".pdf"));
    if (files.length === 0) {
      alert("请选择 .pdf 文件");
      return;
    }

    setLoading(true);
    try {
      const results = await importDeutscheBankPdfBatch(files);
      await loadStatus();
      onSuccess();

      const totalImported = results.reduce((s, r) => s + r.imported, 0);
      const totalParsed = results.reduce((s, r) => s + r.transactions_parsed, 0);
      const totalSkipped = results.reduce((s, r) => s + r.skipped, 0);
      const balanceUpdated = results.some((r) => r.balance_updated);
      const failed = results.filter((r) => r.imported === 0 && r.transactions_parsed === 0);

      alert(
        `PDF 批量导入完成（${files.length} 个文件）\n识别: ${totalParsed} 条\n导入: ${totalImported} 条\n跳过: ${totalSkipped} 条` +
          (balanceUpdated ? "\n已用 PDF 期末余额更新 Girokonto" : "") +
          (failed.length > 0 ? `\n\n${failed.length} 个文件未识别到交易，请检查是否为德银 PDF` : "")
      );
    } catch (err) {
      alert(err instanceof Error ? err.message : "PDF 导入失败");
    } finally {
      setLoading(false);
      if (pdfInputRef.current) pdfInputRef.current.value = "";
    }
  };

  const handleImportUmsaetze = async (file: File) => {
    setLoading(true);
    try {
      const result = await importDeutscheBankUmsaetze(file);
      await loadStatus();
      onSuccess();
      const errPreview = result.errors.slice(0, 3).join("\n");
      alert(
        `Umsätze 导入完成\n成功: ${result.imported} 条\n跳过: ${result.skipped} 条` +
          (errPreview ? `\n\n部分错误:\n${errPreview}` : "")
      );
    } catch (err) {
      alert(err instanceof Error ? err.message : "导入失败");
    } finally {
      setLoading(false);
      if (umsaetzeInputRef.current) umsaetzeInputRef.current.value = "";
    }
  };

  const handleImportBalanceHistory = async (file: File) => {
    setLoading(true);
    try {
      const result = await importDeutscheBankBalanceHistory(file);
      await loadStatus();
      onSuccess();
      alert(
        `余额历史导入完成\n成功: ${result.imported} 条\n跳过: ${result.skipped} 条`
      );
    } catch (err) {
      alert(err instanceof Error ? err.message : "导入失败");
    } finally {
      setLoading(false);
      if (balanceInputRef.current) balanceInputRef.current.value = "";
    }
  };

  if (!open) {
    if (hideTrigger) return null;
    return (
      <button
        onClick={() => setOpen(true)}
        className="flex items-center gap-2 px-4 py-2 bg-blue-700 text-white rounded-lg hover:bg-blue-800 transition-colors text-sm font-medium"
      >
        <Building2 className="w-4 h-4" />
        管理德意志银行
      </button>
    );
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-lg max-h-[90vh] overflow-hidden flex flex-col">
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-100">
          <div>
            <h2 className="text-lg font-semibold text-gray-900">德意志银行</h2>
            <p className="text-xs text-gray-400 mt-0.5">手动录入余额 + 上传 PDF 自动解析历史</p>
          </div>
          <button onClick={() => setOpen(false)} className="p-1 hover:bg-gray-100 rounded-lg">
            <X className="w-5 h-5 text-gray-500" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-5">
          {status && (
            <div className="p-4 rounded-xl bg-blue-50 flex items-start gap-3">
              <Building2 className="w-5 h-5 text-blue-700 shrink-0 mt-0.5" />
              <div>
                <p className="text-sm font-medium text-gray-900">
                  {status.account_count > 0
                    ? `已录入 ${status.account_count} 个账户，合计 ${formatCurrency(status.total_eur, "EUR")}`
                    : "尚未录入账户余额"}
                </p>
                <p className="text-xs text-gray-600 mt-0.5">
                  历史交易 {status.transaction_count} 条 · 余额快照 {status.balance_history_count} 条
                </p>
              </div>
            </div>
          )}

          {/* PDF 导入 — 德银只能导出 PDF 时的主入口 */}
          <div className="border-2 border-dashed border-blue-200 rounded-xl p-4 space-y-3 bg-blue-50/30">
            <h3 className="text-sm font-medium text-gray-900 flex items-center gap-2">
              <FileText className="w-4 h-4 text-blue-700" />
              上传德银 PDF（推荐）
            </h3>
            <p className="text-xs text-gray-600">
              支持 <strong>Finanzübersicht</strong>（网银财务概览打印 PDF）、Kontoauszug 对账单。
            </p>
            <input
              ref={pdfInputRef}
              type="file"
              accept=".pdf,application/pdf"
              multiple
              disabled={loading}
              onChange={(e) => handleImportPdf(e.target.files)}
              className="block w-full text-xs text-gray-500 file:mr-3 file:py-2 file:px-4 file:rounded-lg file:border-0 file:bg-blue-700 file:text-white file:text-xs file:font-medium"
            />
            <p className="text-xs text-gray-400">
              导出：meine.deutsche-bank.de → Finanzübersicht → 选日期范围 → 浏览器打印/另存为 PDF
            </p>
          </div>

          {/* 手动录入 */}
          <div className="border border-gray-100 rounded-xl p-4 space-y-3">
            <h3 className="text-sm font-medium text-gray-900 flex items-center gap-2">
              <Plus className="w-4 h-4" />
              录入当前余额
            </h3>
            <div className="grid grid-cols-2 gap-2">
              <input
                type="text"
                placeholder="账户名称（如 Girokonto）"
                value={accountForm.name}
                onChange={(e) => setAccountForm((f) => ({ ...f, name: e.target.value }))}
                className="col-span-2 px-3 py-2 border border-gray-200 rounded-lg text-sm"
              />
              <input
                type="number"
                step="0.01"
                placeholder="余额"
                value={accountForm.value}
                onChange={(e) => setAccountForm((f) => ({ ...f, value: e.target.value }))}
                className="px-3 py-2 border border-gray-200 rounded-lg text-sm"
              />
              <select
                value={accountForm.currency}
                onChange={(e) => setAccountForm((f) => ({ ...f, currency: e.target.value }))}
                className="px-3 py-2 border border-gray-200 rounded-lg text-sm"
              >
                <option value="EUR">EUR</option>
                <option value="USD">USD</option>
                <option value="CNY">CNY</option>
              </select>
              <input
                type="text"
                placeholder="备注（可选）"
                value={accountForm.note}
                onChange={(e) => setAccountForm((f) => ({ ...f, note: e.target.value }))}
                className="col-span-2 px-3 py-2 border border-gray-200 rounded-lg text-sm"
              />
            </div>
            <button
              onClick={handleSaveAccount}
              disabled={loading}
              className="w-full py-2 bg-blue-700 text-white rounded-lg text-sm font-medium disabled:opacity-50"
            >
              保存余额
            </button>
          </div>

          {accounts.length > 0 && (
            <div className="border border-gray-100 rounded-xl overflow-hidden">
              <div className="bg-gray-50 px-4 py-2 text-xs font-medium text-gray-500">
                已录入账户
              </div>
              <ul className="divide-y divide-gray-50">
                {accounts.map((acc) => (
                  <li key={acc.id} className="px-4 py-3 text-sm flex justify-between">
                    <div>
                      <p className="font-medium text-gray-900">{acc.name}</p>
                      <p className="text-xs text-gray-400">{formatDate(acc.recorded_at)}</p>
                    </div>
                    <p className="font-medium text-gray-700">
                      {formatCurrency(acc.value, acc.currency)}
                    </p>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* CSV 导入（备用） */}
          <div className="border border-gray-100 rounded-xl p-4 space-y-3">
            <h3 className="text-sm font-medium text-gray-900 flex items-center gap-2">
              <FileUp className="w-4 h-4" />
              导入 CSV（如有）
            </h3>
            <div className="space-y-2">
              <label className="block">
                <span className="text-xs text-gray-600 mb-1 block">
                  德银网银 Umsätze 导出（含 Buchungstag、Betrag、Saldo）
                </span>
                <input
                  ref={umsaetzeInputRef}
                  type="file"
                  accept=".csv,.txt"
                  disabled={loading}
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) handleImportUmsaetze(file);
                  }}
                  className="block w-full text-xs text-gray-500 file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:bg-blue-50 file:text-blue-700 file:text-xs"
                />
              </label>
              <label className="block">
                <span className="text-xs text-gray-600 mb-1 block">
                  余额历史快照（date, account, balance, currency）
                </span>
                <input
                  ref={balanceInputRef}
                  type="file"
                  accept=".csv,.txt"
                  disabled={loading}
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) handleImportBalanceHistory(file);
                  }}
                  className="block w-full text-xs text-gray-500 file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:bg-gray-50 file:text-gray-700 file:text-xs"
                />
              </label>
            </div>
            <p className="text-xs text-gray-400">
              若网银提供 CSV 导出，也可直接上传（含 Buchungstag、Betrag、Saldo）
            </p>
          </div>

          <button
            onClick={handleSync}
            disabled={loading}
            className="flex items-center justify-center gap-2 w-full py-2 border border-gray-200 rounded-lg text-sm text-gray-700 hover:bg-gray-50 disabled:opacity-50"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
            刷新同步到净资产
          </button>

          <div className="text-xs text-gray-500 bg-gray-50 rounded-lg p-4 space-y-1">
            <p className="font-medium text-gray-700">说明</p>
            <p>· PDF：上传德银 Kontoauszug 或 Umsätze 导出，自动转交易记录</p>
            <p>· 当前余额：手动录入 Girokonto 余额（与 PDF 历史互补）</p>
            <p>· 有 Saldo / Alter Saldo 时，历史趋势图会自动更新</p>
          </div>
        </div>
      </div>
    </div>
  );
}
