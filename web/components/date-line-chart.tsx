"use client";

import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { TooltipContentProps } from "recharts";

import { PointerWatch, useChartPointer } from "@/components/chart-pointer";
import { SiteName } from "@/components/site-name";
import { TOTAL_COLOR, TOTAL_KEY, formatDate, formatShortDate } from "@/lib/format";

// 区切りごとの折れ線（docs/01_design/screen_design.md §5・§7・§9、design_guideline.md §5）。
// 推移の節（SEO・アクセス・GA4。trend-section.tsx）、SEO のインデックスの節、クローラーの中身で使う（1時間・1日。目盛りとカードの見出しの書き方を渡す）。
// 補助線は横だけ、縦軸は右、各値に点、ホバーで縦線と全系列の値のカード（いちばん上の線より下にあるときだけ。スクロールしたら消す。
// chart-pointer.tsx）。比べる期間は、同じ色の薄い破線で重ねる

// 比べる期間の破線の濃さ。この期間の線より目立たないよう薄くする（凡例の破線もこれに合わせる）
export const COMPARE_OPACITY = 0.45;

// compare_date は、その日と並べる比べる期間の日（期間の何日目かでそろえる）
export type DateRow = { date: string; compare_date?: string | null } & Record<string, string | number | null | undefined>;

export type Series = {
  key: string;
  name: string;
  color: string | undefined;
  compareKey?: string; // 比べる期間の値の列。あれば破線で重ねる
  total?: boolean; // 合計。ホバーのカードで区切って最後に出す
};

export type ChartProps = {
  rows: DateRow[];
  series: Series[];
  format: (value: number) => string;
  axisFormat: (value: number) => string;
  fitToValues?: boolean; // 縦軸を 0 からではなく、値のある範囲に合わせる（掲載順位。0 からだと線が潰れる）
  tickFormat?: (key: string) => string; // 横軸の目盛り（既定は 11/23）
  // ホバーのカードの列の見出し。main はこの期間の値（比べる期間の列で、年が違うかを見るため）
  headFormat?: (key: string, main: string) => string;
};

// サイトの線の列の名前（s1・s2…）と、比べる期間の列の名前（s1_cmp）
export const siteKey = (siteId: number) => `s${siteId}`;
export const compareKey = (key: string) => `${key}_cmp`;

// サイトごとの線と、合計の線（showTotal のとき）。showCompare なら、比べる期間の破線も重ねる
export function siteSeries(
  sites: { site_id: number; name: string }[],
  colors: Map<number, string>,
  showCompare: boolean,
  showTotal: boolean,
): Series[] {
  const withCompare = (key: string) => (showCompare ? compareKey(key) : undefined);
  return [
    ...sites.map((s) => ({ key: siteKey(s.site_id), name: s.name, color: colors.get(s.site_id), compareKey: withCompare(siteKey(s.site_id)) })),
    ...(showTotal ? [{ key: TOTAL_KEY, name: "合計", color: TOTAL_COLOR, compareKey: withCompare(TOTAL_KEY), total: true }] : []),
  ];
}

// 区切りごとの行（サイトごとの値と合計）。比べる期間は、何番目の区切りかでそろえて同じ行に入れる。
// 合計の比べる線は、どのサイトも比べられるときだけ（比べられないサイト（GA4 で、比べる期間に取り込んだ数字が無い）を
// 抜いて足すと、少なく出るため。2026-12-01 のレビュー）
export function siteRows<S extends { site_id: number }, P>(
  sites: S[],
  points: (site: S) => P[],
  comparePoints: (site: S) => P[] | null | undefined,
  time: (point: P) => string,
  value: (point: P) => number | null,
  total: (points: P[]) => number | null,
  withCompare: boolean,
): DateRow[] {
  const first = sites[0];
  if (!first) return [];
  return points(first).map((point, i) => {
    const befores = sites.map((s) => comparePoints(s)?.[i]);
    const known = befores.filter((p): p is P => p !== undefined);
    const row: DateRow = { date: time(point), compare_date: withCompare && known[0] ? time(known[0]) : null };
    sites.forEach((site, j) => {
      row[siteKey(site.site_id)] = value(points(site)[i]);
      const before = befores[j];
      if (row.compare_date && before) row[compareKey(siteKey(site.site_id))] = value(before);
    });
    row[TOTAL_KEY] = total(sites.map((s) => points(s)[i]));
    if (row.compare_date && known.length === sites.length) row[compareKey(TOTAL_KEY)] = total(known);
    return row;
  });
}

// 既定の見出し。前年と比べるときは、年が違うことがわかるよう、比べる日に年を付ける
function dateHead(key: string, main: string): string {
  return formatDate(key, { weekday: true, year: key.slice(0, 4) !== main.slice(0, 4) });
}

// ホバーのカード。指標の名前の見出しは出さず、行の間を詰めて高さを抑える（2026-12-06 利用者の依頼。指標はグラフの上の切り替えで
// わかる。初めは「セッション」などの見出しがあり、行の間も広く、スマホで線を大きく隠した）
function TooltipCard({ active, payload, series, format, headFormat = dateHead }: TooltipContentProps & ChartProps) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload as DateRow;
  // 比べる期間の日。比べる期間のほうが短いときは、終わりのほうの日にない
  const compareDate = series.some((s) => s.compareKey) ? row.compare_date : null;
  const hasCompare = Boolean(compareDate);
  const value = (key: string | undefined) => {
    const v = key === undefined ? undefined : row[key];
    return typeof v === "number" ? format(v) : "—";
  };
  return (
    <div className="min-w-48 rounded-xl border bg-surface px-3 py-2 text-xs leading-snug shadow-pop">
      <table className="w-full tabular-nums">
        <thead className="text-ink-3">
          <tr>
            <th />
            <th className="pb-1 pl-4 text-right font-normal">{headFormat(row.date, row.date)}</th>
            {compareDate && <th className="pb-1 pl-4 text-right font-normal">{headFormat(compareDate, row.date)}</th>}
          </tr>
        </thead>
        <tbody>
          {series.map((s) => (
            <tr key={s.key} className={s.total ? "border-t font-medium text-ink [&>td]:pt-1" : undefined}>
              <td>
                <SiteName name={s.name} color={s.color} className={s.total ? undefined : "text-ink-2"} />
              </td>
              <td className="pl-4 text-right font-medium text-ink">{value(s.key)}</td>
              {hasCompare && <td className="pl-4 text-right text-ink-2">{value(s.compareKey)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function DateLineChart(props: ChartProps) {
  const { rows, series, axisFormat, fitToValues = false, tickFormat = formatShortDate } = props;
  // 横軸の目盛りは、始め・真ん中・終わりの3つ
  const ticks = rows.length ? [...new Set([0, Math.floor((rows.length - 1) / 2), rows.length - 1])].map((i) => rows[i].date) : [];
  const pointer = useChartPointer();
  const lineKeys = series.flatMap((s) => (s.compareKey ? [s.key, s.compareKey] : [s.key])); // 描く線（比べる期間の破線も）

  return (
    <div className="h-72 w-full [&_.recharts-cartesian-axis-tick_text]:tabular-nums">
      <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 800, height: 288 }}>
        {/* 左右の余白は、横軸の端の目盛りが切れない幅 */}
        <LineChart
          data={rows}
          margin={{ top: 8, right: 16, bottom: 0, left: 24 }}
          onMouseMove={pointer.resume}
          onTouchStart={pointer.resume}
        >
          <PointerWatch keys={lineKeys} onChange={pointer.setOnLines} />
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          <XAxis
            dataKey="date"
            ticks={ticks}
            tickFormatter={tickFormat}
            tickLine={false}
            axisLine={{ stroke: "var(--axis)" }}
            tick={{ fill: "var(--ink-3)", fontSize: 12 }}
            interval={0}
          />
          <YAxis
            orientation="right"
            domain={fitToValues ? ["auto", "auto"] : [0, "auto"]}
            axisLine={false}
            tickLine={false}
            width={48}
            tickFormatter={axisFormat}
            tick={{ fill: "var(--ink-3)", fontSize: 12 }}
          />
          <Tooltip
            active={pointer.visible ? undefined : false}
            content={(p) => <TooltipCard {...p} {...props} />}
            cursor={{ stroke: "var(--ink-3)", strokeWidth: 1 }}
          />
          {/* 比べる期間の破線を先に描き、この期間の線の下に置く。破線には点を付けない（この期間の線と見分けるため） */}
          {series
            .filter((s) => s.compareKey)
            .map((s) => (
              <Line
                key={s.compareKey}
                dataKey={s.compareKey}
                name={`${s.name}（比べる期間）`}
                type="linear"
                stroke={s.color}
                strokeOpacity={COMPARE_OPACITY}
                strokeWidth={2}
                strokeDasharray="4 4"
                dot={false}
                activeDot={false}
                isAnimationActive={false}
              />
            ))}
          {/* 合計は series の最後に置き、サイトの線の上に出す */}
          {series.map((s) => (
            <Line
              key={s.key}
              dataKey={s.key}
              name={s.name}
              type="linear"
              stroke={s.color}
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
              dot={{ r: 3, fill: s.color, stroke: "var(--surface)", strokeWidth: 1.5 }}
              activeDot={pointer.visible && { r: 5, fill: s.color, stroke: "var(--surface)", strokeWidth: 2 }}
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
