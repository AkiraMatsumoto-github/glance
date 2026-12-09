"use client";

import { type ReactNode, useState } from "react";

import { DialogBlock } from "@/components/data-dialog";
import { COMPARE_OPACITY, type ChartProps, DateLineChart, siteRows, siteSeries } from "@/components/date-line-chart";
import { PANEL } from "@/components/section";
import { SeriesLegend } from "@/components/series-legend";
import { SelectPrompt } from "@/components/site-selection";
import { Checkbox } from "@/components/ui/checkbox";

// 推移の節（docs/01_design/screen_design.md §7・§9・§10）。SEO の日ごとの推移・アクセスのリクエストの推移・GA4 の推移で使う。
// 選んだサイトと合計の線。比べる期間は、何番目の区切りかでそろえて破線で重ねる（線が倍になって読みにくくなるので、初めは重ねない）。
// ダイアログの中の推移（SiteTrend）も、同じ作りにする

type Site = { site_id: number; name: string };

// 「比べる期間を重ねる」のチェック
export function CompareToggle({ checked, onChange }: { checked: boolean; onChange: (checked: boolean) => void }) {
  return (
    <label className="ml-auto flex cursor-pointer items-center gap-2 text-sm text-ink-2">
      <Checkbox checked={checked} onCheckedChange={onChange} />
      比べる期間を重ねる
    </label>
  );
}

// 凡例。重ねているときは、破線の見方を続ける
export function TrendLegend({
  sites,
  colors,
  showTotal,
  showCompare,
}: {
  sites: Site[];
  colors: Map<number, string>;
  showTotal: boolean;
  showCompare: boolean;
}) {
  return (
    <SeriesLegend sites={sites} colors={colors} showTotal={showTotal}>
      {showCompare && (
        <li className="flex items-center gap-1.5">
          <span className="w-4 border-t-2 border-dashed border-ink-3" style={{ opacity: COMPARE_OPACITY }} aria-hidden />
          比べる期間
        </li>
      )}
    </SeriesLegend>
  );
}

export function TrendSection<S extends Site, P>({
  title,
  note,
  controls,
  sites,
  colors,
  showTotal,
  hasCompare,
  points,
  comparePoints,
  time,
  value,
  total,
  chart,
}: {
  title: string;
  note?: string; // 題の横の小さな字（「1時間ごと」など）
  controls?: ReactNode; // 指標の切り替えなど
  sites: S[]; // 選んだサイト
  colors: Map<number, string>;
  showTotal: boolean;
  hasCompare: boolean;
  points: (site: S) => P[];
  comparePoints: (site: S) => P[] | null;
  time: (point: P) => string;
  value: (point: P) => number | null;
  total: (points: P[]) => number | null;
  chart: Omit<ChartProps, "rows" | "series">;
}) {
  const [overlay, setOverlay] = useState(false);
  const showCompare = hasCompare && overlay;
  return (
    <section className={PANEL}>
      <div className="border-b px-4 py-3">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="text-base font-medium">{title}</h2>
          {note && <span className="text-xs text-ink-3">{note}</span>}
          {controls}
          {/* 比べないときは、重ねるものがないので出さない */}
          {hasCompare && <CompareToggle checked={overlay} onChange={setOverlay} />}
        </div>
        {sites.length > 0 && <TrendLegend sites={sites} colors={colors} showTotal={showTotal} showCompare={showCompare} />}
      </div>
      <div className="px-2 py-4">
        {sites.length > 0 ? (
          <DateLineChart
            rows={siteRows(sites, points, comparePoints, time, value, total, showCompare)}
            series={siteSeries(sites, colors, showCompare, showTotal)}
            {...chart}
          />
        ) : (
          <SelectPrompt />
        )}
      </div>
    </section>
  );
}

// ダイアログの中の、サイトごとの推移（アクセスのクローラー、GA4 のチャネル・参照元/メディアの中身）。全サイトの線と合計
export function SiteTrend<P>({
  title,
  sites,
  colors,
  time,
  value,
  chart,
}: {
  title: string; // 見出し（「サイトごとの推移（1時間ごと）」）
  sites: (Site & { series: P[]; compare_series: P[] | null })[];
  colors: Map<number, string>;
  time: (point: P) => string;
  value: (point: P) => number;
  chart: Omit<ChartProps, "rows" | "series">;
}) {
  const [overlay, setOverlay] = useState(false);
  const hasCompare = sites.some((s) => s.compare_series !== null);
  const showCompare = hasCompare && overlay;
  const rows = siteRows(
    sites,
    (s) => s.series,
    (s) => s.compare_series,
    time,
    value,
    (points) => points.reduce((n, p) => n + value(p), 0),
    showCompare,
  );
  return (
    <DialogBlock title={title} controls={hasCompare && <CompareToggle checked={overlay} onChange={setOverlay} />}>
      <TrendLegend sites={sites} colors={colors} showTotal showCompare={showCompare} />
      <DateLineChart rows={rows} series={siteSeries(sites, colors, showCompare, true)} {...chart} />
    </DialogBlock>
  );
}
