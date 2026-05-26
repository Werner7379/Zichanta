"use client";



import { TrChartRangeTabs, TrPriceChart } from "@/components/tr/TrPriceChart";
import { formatCurrency, formatDate, formatNumber, formatPct, formatQuantity, isTrPositionClosed, pickGainLossPct, pickTotalReturnAfterTaxPct, pickTotalReturnPct } from "@/lib/api";
import { useTrDateRangeContext } from "@/contexts/TrDateRangeContext";
import { useAppBasePath } from "@/hooks/useAppBasePath";

import type { TrChartRange } from "@/lib/types";

import { RefreshCw } from "lucide-react";

import Link from "next/link";

import { useParams } from "next/navigation";

import { useState } from "react";
import { useTrCompanyDetailQuery } from "@/hooks/useTrQueries";



const TX_LABELS: Record<string, string> = {

  buy: "买入",

  sell: "卖出",

  dividend: "分红",

  tax_refund: "Steuerkorrektur",

  deposit: "存入",

  withdrawal: "取出",

  fee: "费用",

  transfer: "转账",

  other: "其他",

};



function PnlCell({ value, currency }: { value: string | null; currency: string }) {

  if (!value) return <>—</>;

  const num = parseFloat(value);

  return (

    <span className={num >= 0 ? "text-green-600" : "text-red-600"}>

      {num >= 0 ? "+" : ""}

      {formatCurrency(num, currency)}

    </span>

  );

}



export default function TrCompanyDetailPage() {

  const params = useParams();
  const base = useAppBasePath();

  const symbol = decodeURIComponent(params.symbol as string);

  const { startDate, endDate, isFiltered } = useTrDateRangeContext();

  const {
    data: detail,
    isLoading,
    isFetching: isValidating,
    error,
    refetch: refresh,
  } = useTrCompanyDetailQuery(symbol, startDate || undefined, endDate || undefined);
  const errorMessage = error instanceof Error ? error.message : null;

  const [chartRange, setChartRange] = useState<TrChartRange>("1m");
  const s = detail?.summary;
  const isClosed = s ? isTrPositionClosed(s.quantity_held) : false;

  const summaryCards = s
    ? isClosed
      ? ([
          { label: "总盈亏（税后）", kind: "money" as const, value: s.total_pnl },
          { label: "已实现（税前）", kind: "money" as const, value: s.realized_pnl },
          { label: "已实现（税后）", kind: "money" as const, value: s.realized_pnl_after_tax },
          {
            label: "总盈利率（税前）",
            kind: "pct" as const,
            value: pickTotalReturnPct(s),
          },
          {
            label: "总盈利率（税后）",
            kind: "pct" as const,
            value: pickTotalReturnAfterTaxPct(s),
          },
          { label: "累计投入", kind: "money" as const, value: s.total_invested },
        ] as const)
      : ([
          { label: "总盈亏（税后）", kind: "money" as const, value: s.total_pnl },
          { label: "已实现（税前）", kind: "money" as const, value: s.realized_pnl },
          { label: "已实现（税后）", kind: "money" as const, value: s.realized_pnl_after_tax },
          { label: "未实现", kind: "money" as const, value: s.unrealized_pnl },
          { label: "浮盈比例", kind: "pct" as const, value: s.unrealized_gain_pct },
          { label: "浮亏比例", kind: "pct" as const, value: pickGainLossPct(null, s.unrealized_loss_pct) },
          {
            label: "总盈利率（税前）",
            kind: "pct" as const,
            value: pickTotalReturnPct(s),
          },
          {
            label: "总盈利率（税后）",
            kind: "pct" as const,
            value: pickTotalReturnAfterTaxPct(s),
          },
          {
            label: "清仓税后盈利",
            kind: "pct" as const,
            value: s.net_profit_after_tax_pct,
          },
          { label: "当前持仓", kind: "raw" as const, value: formatQuantity(s.quantity_held) },
        ] as const)
    : [];



  return (

    <main className="max-w-6xl mx-auto px-4 sm:px-6 py-8 space-y-6">

      <div className="flex items-center justify-between gap-4">

        <div className="min-w-0">

          <Link href={`${base}/tr/companies`} className="text-xs text-primary-600 hover:underline">

            ← 返回历史投资回顾

          </Link>

          <h1 className="text-2xl font-bold text-gray-900 truncate mt-1">

            {s?.name || symbol}

          </h1>

          <p className="text-sm text-gray-500 font-mono">{symbol}</p>

          {isFiltered && startDate && endDate && (

            <p className="text-xs text-gray-400 mt-1">

              统计时段 {startDate} 至 {endDate}

            </p>

          )}

          {isValidating && detail && (
            <p className="text-xs text-primary-500 mt-1 flex items-center gap-1">
              <RefreshCw className="w-3 h-3 animate-spin" />
              正在更新数据…
            </p>
          )}

        </div>

        <button

          type="button"

          onClick={() => void refresh()}

          disabled={isValidating}

          className="p-2 border border-gray-200 rounded-lg bg-white hover:bg-gray-50 disabled:opacity-50 shrink-0"

        >

          <RefreshCw className={`w-4 h-4 ${isValidating ? "animate-spin" : ""}`} />

        </button>

      </div>

        {errorMessage && (

          <p className="text-red-500 text-sm bg-red-50 border border-red-100 rounded-lg px-4 py-3">

            {errorMessage}

          </p>

        )}



        <section className="bg-white rounded-2xl border border-gray-100 shadow-sm p-4 space-y-3">

          <div className="flex flex-wrap items-center justify-between gap-3">

            <h2 className="text-sm font-semibold text-gray-900">走势（Yahoo 优先 · 衍生品 TR）</h2>

            <TrChartRangeTabs value={chartRange} onChange={setChartRange} />

          </div>

          <TrPriceChart

            symbol={symbol}

            name={s?.name || symbol}

            chartRange={chartRange}

            heightClass="h-56"

          />

        </section>



        {s && (

          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-5 gap-3">

            {summaryCards.map((item) => (

              <div key={item.label} className="bg-white rounded-xl border border-gray-100 p-4">

                <p className="text-xs text-gray-500">{item.label}</p>

                <p className="text-base font-semibold text-gray-900 mt-1">

                  {item.kind === "raw"

                    ? item.value

                    : item.kind === "pct"

                      ? formatPct(item.value)

                      : formatCurrency(item.value, s.currency)}

                </p>

              </div>

            ))}

          </div>

        )}



        {s && (

          <div className="bg-white rounded-xl border border-gray-100 p-4 text-sm text-gray-600 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3">

            <div>累计投入：{formatCurrency(s.total_invested, s.currency)}</div>

            <div>累计卖出：{formatCurrency(s.total_proceeds, s.currency)}</div>

            <div>买入 {s.buy_count} 次 · 卖出 {s.sell_count} 次</div>

            <div>预扣税费：{formatCurrency(s.total_taxes_withheld, s.currency)}</div>

            <div>资本利得税：{formatCurrency(s.total_capital_gains_tax, s.currency)}</div>

            <div>团结税：{formatCurrency(s.total_solidarity_tax, s.currency)}</div>

            <div>Steuerkorrektur：{formatCurrency(s.total_tax_refunds, s.currency)}</div>

            <div>
              TR Ask 价：
              {detail?.ask_price
                ? formatCurrency(detail.ask_price, s.currency)
                : "—"}
            </div>

            <div>
              TR Bid 价：
              {detail?.bid_price
                ? formatCurrency(detail.bid_price, s.currency)
                : "—"}
              {detail?.quote_exchange && (
                <span className="text-gray-400 ml-1">({detail.quote_exchange})</span>
              )}
            </div>

            <div>
              市盈率 (PE)：
              {detail?.pe_ratio ? formatNumber(detail.pe_ratio) : "—"}
              {detail?.pe_error && !detail?.pe_ratio && (
                <span className="text-gray-400 ml-1 text-xs">（{detail.pe_error}）</span>
              )}
            </div>

            <div>
              动态市盈率：
              {detail?.forward_pe ? formatNumber(detail.forward_pe) : "—"}
            </div>

            {s.current_price && (

              <div>同步现价：{formatCurrency(s.current_price, s.currency)}</div>

            )}

            {s.market_value && (

              <div>市值：{formatCurrency(s.market_value, s.currency)}</div>

            )}

          </div>

        )}



        <div className="bg-white rounded-2xl border border-gray-100 overflow-hidden">

          <div className="px-5 py-4 border-b border-gray-50">

            <h2 className="font-semibold text-gray-900">交易与盈亏记录</h2>

            <p className="text-xs text-gray-400 mt-1">

              卖出盈利时 TR 会预扣 25% 资本利得税 + 1.374% 团结税；Steuerkorrektur 为后续重新结算退回/补扣
              {detail?.tr_api_transactions && (
                <span className="block mt-1 text-amber-600">
                  以下交易记录实时来自 TR API（本地数据库暂无该衍生品记录）
                </span>
              )}

            </p>

          </div>



          {isLoading && !detail ? (

            <p className="text-center text-gray-400 py-12">加载中...</p>

          ) : !detail?.transactions.length ? (

            <p className="text-center text-gray-400 py-12">
              无交易记录
              {s && parseFloat(s.quantity_held) > 0 && (
                <span className="block mt-2 text-xs text-amber-600 max-w-md mx-auto">
                  盈亏来自 TR 持仓同步（成本价 × 数量 vs 现价）。请点击顶栏「同步」导入交易历史，或在设置中导入官方 Transaction export.csv。
                </span>
              )}
            </p>

          ) : (

            <div className="overflow-x-auto">

              <table className="w-full text-sm min-w-[1100px]">

                <thead>

                  <tr className="border-b border-gray-100 bg-gray-50/50">

                    <th className="text-left py-3 px-3 font-medium text-gray-500">日期</th>

                    <th className="text-left py-3 px-3 font-medium text-gray-500">类型</th>

                    <th className="text-right py-3 px-3 font-medium text-gray-500">数量</th>

                    <th className="text-right py-3 px-3 font-medium text-gray-500">单价</th>

                    <th className="text-right py-3 px-3 font-medium text-gray-500">金额</th>

                    <th className="text-right py-3 px-3 font-medium text-gray-500">本笔盈亏</th>

                    <th className="text-right py-3 px-3 font-medium text-gray-500">资本利得税</th>

                    <th className="text-right py-3 px-3 font-medium text-gray-500">团结税</th>

                    <th className="text-right py-3 px-3 font-medium text-gray-500">税后盈亏</th>

                    <th className="text-right py-3 px-3 font-medium text-gray-500">累计税后</th>

                    <th className="text-right py-3 px-3 font-medium text-gray-500">持仓后</th>

                  </tr>

                </thead>

                <tbody>

                  {detail.transactions.map((tx) => (

                    <tr key={tx.id} className="border-b border-gray-50 hover:bg-gray-50/50">

                      <td className="py-3 px-3 text-gray-600 whitespace-nowrap">

                        {formatDate(tx.executed_at)}

                      </td>

                      <td className="py-3 px-3">

                        {TX_LABELS[tx.transaction_type] || tx.transaction_type}

                      </td>

                      <td className="py-3 px-3 text-right">

                        {parseFloat(tx.quantity) > 0 ? formatQuantity(tx.quantity) : "—"}

                      </td>

                      <td className="py-3 px-3 text-right">

                        {parseFloat(tx.price) > 0

                          ? formatCurrency(tx.price, tx.currency)

                          : "—"}

                      </td>

                      <td className="py-3 px-3 text-right font-medium">

                        {formatCurrency(tx.total_amount, tx.currency)}

                      </td>

                      <td className="py-3 px-3 text-right">

                        <PnlCell value={tx.pnl_impact} currency={tx.currency} />

                      </td>

                      <td className="py-3 px-3 text-right text-amber-700">

                        {tx.capital_gains_tax

                          ? formatCurrency(tx.capital_gains_tax, tx.currency)

                          : "—"}

                      </td>

                      <td className="py-3 px-3 text-right text-amber-700">

                        {tx.solidarity_tax

                          ? formatCurrency(tx.solidarity_tax, tx.currency)

                          : "—"}

                      </td>

                      <td className="py-3 px-3 text-right">

                        <PnlCell value={tx.net_pnl_after_tax} currency={tx.currency} />

                      </td>

                      <td className="py-3 px-3 text-right text-gray-700">

                        {formatCurrency(tx.cumulative_realized_pnl_after_tax, tx.currency)}

                      </td>

                      <td className="py-3 px-3 text-right text-gray-500">

                        {parseFloat(tx.quantity_after) > 0 ? formatQuantity(tx.quantity_after) : "—"}

                      </td>

                    </tr>

                  ))}

                </tbody>

              </table>

            </div>

          )}

        </div>

    </main>

  );

}


