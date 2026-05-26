"use client";



import { formatCurrency, formatWeight } from "@/lib/api";

import type { SourceBreakdown } from "@/lib/types";

import { SOURCE_COLORS, getCategoryColor } from "@/lib/types";

import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";



interface Props {

  breakdown: SourceBreakdown[];

  totalEur: string;

  subtitle?: string;

}



export default function AssetPieChart({ breakdown, totalEur, subtitle }: Props) {

  const visible = breakdown.filter((b) => b.source !== "paypal");

  const chartTotal =

    visible.reduce((sum, b) => sum + parseFloat(b.total_eur), 0) ||

    parseFloat(totalEur) ||

    0;



  const data = visible

    .filter((b) => parseFloat(b.total_eur) > 0)

    .map((b) => ({

      name: b.source_label,

      value: parseFloat(b.total_eur),

      color: b.category_id

        ? getCategoryColor(b.category_id, b.source_label)

        : SOURCE_COLORS[b.source as keyof typeof SOURCE_COLORS] || "#6b7280",

    }));



  if (data.length === 0) {

    return (

      <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6">

        <h2 className="text-lg font-semibold text-gray-900 mb-4">资产构成</h2>

        <p className="text-gray-400 text-sm text-center py-16">暂无资产数据</p>

      </div>

    );

  }



  return (

    <div className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6">

      <h2 className="text-lg font-semibold text-gray-900 mb-1">资产构成</h2>

      <p className="text-xs text-gray-400 mb-4">

        {subtitle ?? "当前快照"}

        {" · "}

        总计 {formatCurrency(String(chartTotal), "EUR")}

      </p>



      <div className="grid grid-cols-1 md:grid-cols-2 gap-6 items-center">

        <ResponsiveContainer width="100%" height={260}>

          <PieChart>

            <Pie

              data={data}

              dataKey="value"

              nameKey="name"

              cx="50%"

              cy="50%"

              innerRadius={52}

              outerRadius={88}

              paddingAngle={2}

              label={false}

            >

              {data.map((entry, index) => (

                <Cell key={`cell-${index}`} fill={entry.color} />

              ))}

            </Pie>

            <Tooltip

              formatter={(value: number) => formatCurrency(String(value), "EUR")}

            />

          </PieChart>

        </ResponsiveContainer>



        <ul className="space-y-2.5 max-h-[260px] overflow-y-auto pr-1">

          {data.map((item) => {

            const pct = chartTotal > 0 ? (item.value / chartTotal) * 100 : 0;

            return (

              <li

                key={item.name}

                className="flex items-center justify-between gap-3 text-sm"

              >

                <span className="flex items-center gap-2 min-w-0">

                  <span

                    className="w-2.5 h-2.5 rounded-full shrink-0"

                    style={{ backgroundColor: item.color }}

                  />

                  <span className="text-gray-700 truncate" title={item.name}>

                    {item.name}

                  </span>

                </span>

                <span className="text-gray-900 font-medium shrink-0 tabular-nums">

                  {formatWeight(pct)}

                </span>

              </li>

            );

          })}

        </ul>

      </div>

    </div>

  );

}


