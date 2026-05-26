"use client";

import { CheckCircle, FolderPlus, Building2, LineChart, Wallet } from "lucide-react";

interface Props {
  onOpenCategories?: () => void;
  onOpenTradeRepublic?: () => void;
  onOpenDeutscheBank?: () => void;
}

export default function GettingStarted(_props: Props) {
  return (
    <div className="bg-gradient-to-br from-blue-50 to-indigo-50 border border-blue-100 rounded-2xl p-8">
      <h2 className="text-xl font-bold text-gray-900 mb-2">欢迎使用资产塔</h2>
      <p className="text-gray-600 text-sm mb-6">
        目前还没有资产数据。选择你的账户类型开始接入：
      </p>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <div className="bg-white rounded-xl p-4 border border-gray-100">
          <div className="flex items-center gap-2 mb-2">
            <Building2 className="w-5 h-5 text-blue-700" />
            <span className="font-medium text-gray-900">德意志银行</span>
          </div>
          <p className="text-xs text-gray-500 mb-3">
            手动录入 Girokonto 余额，或上传网银导出的 PDF 自动解析历史。
          </p>
          <button
            type="button"
            onClick={() => window.dispatchEvent(new CustomEvent("open-data-source", { detail: "db" }))}
            className="text-xs text-primary-600 font-medium hover:underline"
          >
            去录入 →
          </button>
        </div>
        <div className="bg-white rounded-xl p-4 border border-gray-100">
          <div className="flex items-center gap-2 mb-2">
            <LineChart className="w-5 h-5 text-gray-900" />
            <span className="font-medium text-gray-900">Trade Republic</span>
          </div>
          <p className="text-xs text-gray-500 mb-3">
            配置 TR_PHONE/TR_PIN，App 验证后自动同步持仓与现金。
          </p>
          <button
            type="button"
            onClick={() => window.dispatchEvent(new CustomEvent("open-data-source", { detail: "tr" }))}
            className="text-xs text-primary-600 font-medium hover:underline"
          >
            去连接 →
          </button>
        </div>
        <div className="bg-white rounded-xl p-4 border border-gray-100">
          <div className="flex items-center gap-2 mb-2">
            <Wallet className="w-5 h-5 text-blue-600" />
            <span className="font-medium text-gray-900">PayPal</span>
          </div>
          <p className="text-xs text-gray-500">
            配置 Live 凭证 + Transaction Search 权限，同步时自动拉取余额与近 3 年交易历史。
          </p>
        </div>
        <div className="bg-white rounded-xl p-4 border border-gray-100">
          <div className="flex items-center gap-2 mb-2">
            <FolderPlus className="w-5 h-5 text-green-600" />
            <span className="font-medium text-gray-900">支付宝 / 其他</span>
          </div>
          <p className="text-xs text-gray-500 mb-3">
            无 API 的账户用手动类目录入，完全免费。
          </p>
          <button
            type="button"
            onClick={() => window.dispatchEvent(new CustomEvent("open-data-source", { detail: "category" }))}
            className="text-xs text-primary-600 font-medium hover:underline"
          >
            去录入 →
          </button>
        </div>
      </div>

      <p className="text-xs text-gray-400 flex items-center gap-1">
        <CheckCircle className="w-3.5 h-3.5" />
        推荐 Docker 启动：docker-start.bat
      </p>
    </div>
  );
}
