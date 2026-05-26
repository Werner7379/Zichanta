"use client";

import { finapiConnect, fetchIntegrationSettings, updateIntegrationSettings } from "@/lib/api";
import { usePrivacyMode } from "@/contexts/PrivacyModeContext";
import { maskSecret, maskText } from "@/lib/privacy-store";
import type { IntegrationConfig, IntegrationsSettings } from "@/lib/types";
import { RefreshCw, Save } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

const INTEGRATION_GUIDES: Record<
  string,
  { steps: string[]; links: { label: string; href: string }[] }
> = {
  trade_republic: {
    steps: [
      "交易历史（盈亏、税单对照）请用 TR App 官方 CSV，不要用 pytr 自动同步覆盖。",
      "下载官方 CSV：App → 右上角头像（个人资料）→ Kontoauszüge → Transaktionsexport → 选择起止日期（建议开户至今）→ 下载 Transaction export.csv。",
      "在本应用「管理 Trade Republic → 官方 CSV」上传该文件，将全量导入 asset_class、TAX_OPTIMIZATION（Freistellungsauftrag 退税）等字段。",
      "持仓与现金仍通过 pytr API 自动同步：在集成设置填写手机号与 PIN，顶栏点「同步 → Trade Republic」。",
      "可选：若遇到 WAF 拦截，可填写 WAF Token；自动同步间隔设为 0 表示关闭定时同步。",
    ],
    links: [
      { label: "Trade Republic 官网", href: "https://www.traderepublic.com" },
      { label: "pytr 开源项目（仅持仓）", href: "https://github.com/pytr-org/pytr" },
      { label: "Transaktionsexport 说明", href: "https://www.privatsparer.de/trade-republic-portfolio-performance/" },
    ],
  },
  paypal: {
    steps: [
      "登录 PayPal 开发者控制台，进入 Dashboard → Apps & Credentials。",
      "创建 App（Sandbox 测试或 Live 正式），复制 Client ID 与 Secret 填入上方。",
      "同步正式余额时，将模式设为 live；仅测沙盒则设为 sandbox。",
      "若需导入交易历史，请在 App 权限中启用 Transaction Search，并勾选「同步交易历史」。",
    ],
    links: [
      { label: "PayPal Developer", href: "https://developer.paypal.com" },
      { label: "API 文档", href: "https://developer.paypal.com/api/rest/" },
    ],
  },
  finapi: {
    steps: [
      "在 finAPI 注册账号（可先用 Sandbox 免费测试），创建 Client 获取 Client ID 与 Client Secret。",
      "将 Access URL / Web Form URL 保持为 Sandbox 默认值；上线后可改为 finapi.io 正式地址。",
      "保存上方密钥后，点击页面下方「打开 FinAPI 授权」，在浏览器中登录并选择德意志银行完成授权。",
      "授权成功后回到本应用，在顶栏「数据源 → 德意志银行」同步账户余额。",
    ],
    links: [
      { label: "finAPI 官网", href: "https://www.finapi.io" },
      { label: "API 文档", href: "https://documentation.finapi.io" },
      { label: "Sandbox 注册", href: "https://www.finapi.io/jurisdiction-germany/" },
    ],
  },
};

function IntegrationGuide({ integrationId }: { integrationId: string }) {
  const guide = INTEGRATION_GUIDES[integrationId];
  if (!guide) return null;

  return (
    <div className="rounded-xl border border-gray-100 bg-gray-50/80 px-4 py-3 space-y-2">
      <p className="text-xs font-medium text-gray-600">配置说明</p>
      <ol className="text-xs text-gray-500 space-y-1.5 list-decimal list-inside">
        {guide.steps.map((step) => (
          <li key={step}>{step}</li>
        ))}
      </ol>
      <div className="flex flex-wrap gap-x-4 gap-y-1 pt-1">
        {guide.links.map((link) => (
          <Link
            key={link.href}
            href={link.href}
            target="_blank"
            rel="noopener noreferrer"
            className="text-xs text-primary-600 hover:underline"
          >
            {link.label} ↗
          </Link>
        ))}
      </div>
    </div>
  );
}

function IntegrationSection({
  integration,
  draft,
  onChange,
  privacyMode,
}: {
  integration: IntegrationConfig;
  draft: Record<string, string>;
  onChange: (key: string, value: string) => void;
  privacyMode: boolean;
}) {
  return (
    <section className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6 space-y-4">
      <h2 className="text-lg font-semibold text-gray-900">{integration.label}</h2>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {integration.fields.map((field) => (
          <label key={field.key} className="block space-y-1.5">
            <span className="text-sm font-medium text-gray-700">
              {field.label}
              {field.source === "database" && (
                <span className="ml-2 text-xs text-green-600">已保存</span>
              )}
            </span>
            {field.type === "boolean" ? (
              <select
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm"
                value={draft[field.key] ?? (field.value === "true" ? "true" : "false")}
                onChange={(e) => onChange(field.key, e.target.value)}
              >
                <option value="true">是</option>
                <option value="false">否</option>
              </select>
            ) : (
              <input
                type={field.secret || privacyMode ? "password" : field.type === "number" ? "number" : "text"}
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm"
                placeholder={
                  privacyMode && field.value && !draft[field.key]
                    ? "已隐藏（隐私模式）"
                    : field.secret
                      ? "留空则不修改"
                      : ""
                }
                defaultValue={
                  privacyMode || field.secret ? "" : field.value
                }
                onChange={(e) => onChange(field.key, e.target.value)}
              />
            )}
            {field.value && (field.secret || privacyMode) && (
              <span className="text-xs text-gray-400">
                当前：{privacyMode || field.secret ? maskSecret(field.value.length) : field.value}
              </span>
            )}
          </label>
        ))}
      </div>
      <IntegrationGuide integrationId={integration.id} />
    </section>
  );
}

export default function SettingsPage() {
  const { enabled: privacyMode } = usePrivacyMode();
  const [data, setData] = useState<IntegrationsSettings | null>(null);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [finapiLoading, setFinapiLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await fetchIntegrationSettings());
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleChange = (key: string, value: string) => {
    setDraft((prev) => ({ ...prev, [key]: value }));
  };

  const handleSave = async () => {
    if (Object.keys(draft).length === 0) {
      alert("没有需要保存的更改");
      return;
    }
    setSaving(true);
    try {
      const payload: Record<string, string | boolean | number> = {};
      for (const [key, value] of Object.entries(draft)) {
        if (value === "") continue;
        if (value === "true" || value === "false") {
          payload[key] = value === "true";
        } else if (/^\d+$/.test(value) && key.includes("hours") || key.includes("days")) {
          payload[key] = parseInt(value, 10);
        } else {
          payload[key] = value;
        }
      }
      const updated = await updateIntegrationSettings(payload);
      setData(updated);
      setDraft({});
      alert("设置已保存");
    } catch (err) {
      alert(err instanceof Error ? err.message : "保存失败");
    } finally {
      setSaving(false);
    }
  };

  const handleFinapiConnect = async () => {
    setFinapiLoading(true);
    try {
      const result = await finapiConnect();
      window.open(result.web_form_url, "_blank");
    } catch (err) {
      alert(err instanceof Error ? err.message : "FinAPI 连接失败");
    } finally {
      setFinapiLoading(false);
    }
  };

  return (
    <main className="max-w-4xl mx-auto px-4 sm:px-6 py-8 space-y-6 bg-gray-50 min-h-screen">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">集成设置</h1>
          <p className="text-sm text-gray-500 mt-0.5">配置 TR、PayPal、FinAPI 等 API 密钥</p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={load}
            disabled={loading}
            className="p-2 rounded-lg border border-gray-200 hover:bg-white"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
          </button>
          <button
            type="button"
            onClick={handleSave}
            disabled={saving}
            className="flex items-center gap-2 px-4 py-2 bg-gray-900 text-white rounded-lg text-sm disabled:opacity-50"
          >
            <Save className="w-4 h-4" />
            保存
          </button>
        </div>
      </div>
        {data && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {Object.entries(data.status).map(([key, val]) => (
              <div key={key} className="bg-white rounded-xl border border-gray-100 p-3 text-center">
                <p className="text-xs text-gray-400 truncate">{key}</p>
                <p className="text-sm font-semibold text-gray-900">
                  {privacyMode ? maskText(String(val)) : String(val)}
                </p>
              </div>
            ))}
          </div>
        )}

        {loading && !data && <p className="text-gray-400 text-sm">加载中...</p>}

        {data?.integrations.map((integration) => (
          <IntegrationSection
            key={`${integration.id}-${privacyMode ? "privacy" : "normal"}`}
            integration={integration}
            draft={draft}
            onChange={handleChange}
            privacyMode={privacyMode}
          />
        ))}

        <section className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6 space-y-4">
          <h2 className="text-lg font-semibold text-gray-900">FinAPI 银行授权</h2>
          <p className="text-sm text-gray-500">
            保存上方 FinAPI Client ID / Secret 后，点击下方按钮在浏览器中完成德意志银行 OAuth 授权。
          </p>
          <button
            onClick={handleFinapiConnect}
            disabled={finapiLoading}
            className="px-4 py-2 bg-primary-600 text-white rounded-lg text-sm disabled:opacity-50"
          >
            {finapiLoading ? "连接中..." : "打开 FinAPI 授权"}
          </button>
        </section>

        <p className="text-xs text-gray-400 pb-8">
          配置保存在本地数据库，优先级高于 backend/.env。密钥字段留空表示不修改已有值。
        </p>
    </main>
  );
}
