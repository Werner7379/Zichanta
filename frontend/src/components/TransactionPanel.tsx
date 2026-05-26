"use client";

import {
  dedupeTransactions,
  downloadTransactionsCsv,
  fetchTransactions,
  formatCurrency,
  formatDate,
} from "@/lib/api";
import type { AssetSource, PortfolioTransaction } from "@/lib/types";
import { SOURCE_LABELS } from "@/lib/types";
import { Download, RefreshCw, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

interface Props {
  source: AssetSource;
  startDate?: string;
  endDate?: string;
}

const TX_TYPE_LABELS: Record<string, string> = {
  buy: "买入",
  sell: "卖出",
  deposit: "存入",
  withdrawal: "取出",
  dividend: "分红",
  fee: "费用",
  transfer: "转账",
  other: "其他",
};

export default function TransactionPanel({ source, startDate, endDate }: Props) {
  const [transactions, setTransactions] = useState<PortfolioTransaction[]>([]);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setMessage(null);
    try {
      const txs = await fetchTransactions(source, startDate, endDate);
      setTransactions(txs);
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "加载失败");
    } finally {
      setLoading(false);
    }
  }, [source, startDate, endDate]);

  useEffect(() => {
    load();
  }, [load]);

  const handleExport = () => {
    downloadTransactionsCsv(source, startDate, endDate);
  };

  const handleDedupe = async () => {
    setLoading(true);
    try {
      const result = await dedupeTransactions(source);
      setMessage(result.message);
      await load();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "去重失败");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div>
          <h3 className="text-base font-semibold text-gray-900">
            {SOURCE_LABELS[source]} 交易记录
          </h3>
          <p className="text-xs text-gray-400 mt-0.5">共 {transactions.length} 条</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            onClick={handleExport}
            className="flex items-center gap-1.5 px-3 py-1.5 border border-gray-200 rounded-lg text-xs hover:bg-gray-50"
          >
            <Download className="w-3.5 h-3.5" />
            下载 CSV
          </button>
          <button
            onClick={handleDedupe}
            disabled={loading}
            className="flex items-center gap-1.5 px-3 py-1.5 border border-amber-200 text-amber-700 rounded-lg text-xs hover:bg-amber-50 disabled:opacity-50"
          >
            <ShieldCheck className="w-3.5 h-3.5" />
            自动去重
          </button>
          <button
            onClick={load}
            disabled={loading}
            className="p-1.5 border border-gray-200 rounded-lg hover:bg-gray-50 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {message && (
        <p className="text-xs text-amber-700 bg-amber-50 border border-amber-100 rounded-lg px-3 py-2 mb-3">
          {message}
        </p>
      )}

      {loading && transactions.length === 0 ? (
        <p className="text-sm text-gray-400 py-8 text-center">加载中...</p>
      ) : transactions.length === 0 ? (
        <p className="text-sm text-gray-400 py-8 text-center">暂无交易记录</p>
      ) : (
        <div className="overflow-x-auto max-h-[420px] overflow-y-auto">
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-white">
              <tr className="border-b border-gray-100">
                <th className="text-left py-2 px-2 font-medium text-gray-500">日期</th>
                <th className="text-left py-2 px-2 font-medium text-gray-500">类型</th>
                <th className="text-left py-2 px-2 font-medium text-gray-500">说明</th>
                <th className="text-right py-2 px-2 font-medium text-gray-500">金额</th>
              </tr>
            </thead>
            <tbody>
              {transactions.map((tx) => (
                <tr key={tx.id} className="border-b border-gray-50 hover:bg-gray-50">
                  <td className="py-2 px-2 text-gray-600 whitespace-nowrap">
                    {formatDate(tx.executed_at)}
                  </td>
                  <td className="py-2 px-2 text-gray-600">
                    {TX_TYPE_LABELS[tx.transaction_type] || tx.transaction_type}
                  </td>
                  <td className="py-2 px-2 text-gray-800 max-w-[240px] truncate" title={tx.name}>
                    {tx.name}
                  </td>
                  <td className="py-2 px-2 text-right font-medium text-gray-900 whitespace-nowrap">
                    {formatCurrency(tx.total_amount, tx.currency)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
