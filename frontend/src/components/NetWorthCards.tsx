"use client";

import { formatCurrency } from "@/lib/api";
import { TrendingUp, Wallet } from "lucide-react";

interface Props {
  totalEur: string;
  totalCny: string;
  snapshotAt: string;
}

export default function NetWorthCards({ totalEur, totalCny, snapshotAt }: Props) {
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
      <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6">
        <div className="flex items-center gap-3 mb-4">
          <div className="p-2 bg-blue-50 rounded-lg">
            <Wallet className="w-5 h-5 text-blue-600" />
          </div>
          <span className="text-sm font-medium text-gray-500">总净资产 (EUR)</span>
        </div>
        <p className="text-3xl font-bold text-gray-900 tracking-tight">
          {formatCurrency(totalEur, "EUR")}
        </p>
        <p className="text-xs text-gray-400 mt-2">
          基准货币 · 最后更新 {new Date(snapshotAt).toLocaleString("zh-CN")}
        </p>
      </div>

      <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6">
        <div className="flex items-center gap-3 mb-4">
          <div className="p-2 bg-red-50 rounded-lg">
            <TrendingUp className="w-5 h-5 text-red-600" />
          </div>
          <span className="text-sm font-medium text-gray-500">总净资产 (CNY 等值)</span>
        </div>
        <p className="text-3xl font-bold text-gray-900 tracking-tight">
          {formatCurrency(totalCny, "CNY")}
        </p>
        <p className="text-xs text-gray-400 mt-2">
          基于 ECB 汇率换算
        </p>
      </div>
    </div>
  );
}
