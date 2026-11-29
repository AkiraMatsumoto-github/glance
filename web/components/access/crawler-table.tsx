"use client";

import { useState } from "react";

import { AgentCell, Count, DialogResult, OPEN_ROW, OpenButton, StatusTable, VerifiedCell } from "@/components/access/parts";
import { Section } from "@/components/section";
import { Segmented } from "@/components/segmented";
import { Stat } from "@/components/selectable-card";
import { COMPARE_OPACITY, DateLineChart, siteRows, siteSeries } from "@/components/date-line-chart";
import { SeriesLegend } from "@/components/series-legend";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { bucketFormat, formatCountChange } from "@/lib/access-metrics";
import { formatCompact, formatNumber } from "@/lib/format";
import type { AccessCrawlers, CrawlerCounts, CrawlerItem } from "@/lib/types";
import { useData } from "@/lib/use-data";
import { NUM, cn } from "@/lib/utils";

// クローラー（docs/01_design/screen_design.md §9）。UA を Cloudflare Radar のボットの一覧で運営会社にまとめ、
// 行は運営会社、列は各サイトと合計の表にする（2026-11-29 利用者の依頼。初めはサイトごとのカードだった）。
// 行を押すと、そのクローラーの中身（サイトごとの時間ごとの推移・返したステータス・UA）を出す

type CrawlerMetric = keyof CrawlerCounts;

const METRICS: { value: CrawlerMetric; label: string }[] = [
  { value: "requests", label: "リクエスト" },
  { value: "unverified_requests", label: "判定なし" },
  { value: "blocked", label: "ブロック" },
  { value: "challenged", label: "チャレンジ" },
];

function SiteHead({ name, color }: { name: string; color: string | undefined }) {
  return (
    <span className="flex items-center justify-end gap-1.5">
      <span className="size-2 shrink-0 rounded-full" style={{ backgroundColor: color }} aria-hidden />
      <span className="truncate">{name}</span>
    </span>
  );
}

export function CrawlerTable({
  data,
  colors,
  hasCompare,
  onOpen,
}: {
  data: AccessCrawlers;
  colors: Map<number, string>;
  hasCompare: boolean;
  onOpen: (key: string) => void;
}) {
  const [metric, setMetric] = useState<CrawlerMetric>("requests");
  // 選んだ指標の合計の多い順（同じなら API の並び）
  const rows = [...data.crawlers].sort((a, b) => b.totals[metric] - a.totals[metric]);
  return (
    <Section title="クローラー" controls={<Segmented label="指標" options={METRICS} value={metric} onChange={setMetric} />}>
      {rows.length === 0 ? (
        <p className="px-4 py-6 text-ink-3">この期間に来たクローラーはありません。</p>
      ) : (
        <Table className="min-w-[960px] table-fixed">
          <TableHeader>
            <TableRow>
              <TableHead className="w-10 pl-4">#</TableHead>
              <TableHead>クローラー</TableHead>
              {data.sites.map((s) => (
                <TableHead key={s.site_id} className={`w-28 ${NUM}`}>
                  <SiteHead name={s.name} color={colors.get(s.site_id)} />
                </TableHead>
              ))}
              <TableHead className={`w-24 ${NUM}`}>合計</TableHead>
              {/* 「前と比べて」は、どの指標でも出す（指標で列の数が変わると、クローラーの列の幅が変わるため。2026-11-29） */}
              {hasCompare && <TableHead className={`w-24 ${NUM} pr-4`}>前と比べて</TableHead>}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((row, i) => (
              <TableRow key={row.key} className={OPEN_ROW} onClick={() => onOpen(row.key)}>
                <TableCell className="pl-4 text-ink-3 tabular-nums">{i + 1}</TableCell>
                <TableCell title={row.bots.join("\n")}>
                  <OpenButton>{row.title}</OpenButton>
                  <div className="truncate text-xs text-ink-3">{row.bots.join("、")}</div>
                </TableCell>
                {row.sites.map((s) => (
                  <Count key={s.site_id} value={s[metric]} />
                ))}
                <Count value={row.totals[metric]} className={cn("font-medium", !hasCompare && "pr-4")} />
                {hasCompare && (
                  <TableCell className={`${NUM} pr-4 text-ink-2`}>
                    {formatCountChange(row.totals[metric], row.compare_totals?.[metric]) ?? "—"}
                  </TableCell>
                )}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </Section>
  );
}

// サイト×このクローラーの、時間ごとの推移（サイトごとの線と合計）。比べる期間は、何番目の区切りかでそろえて破線で重ねる
function SiteSeries({ item, colors }: { item: CrawlerItem; colors: Map<number, string> }) {
  const [overlay, setOverlay] = useState(false);
  const hasCompare = item.sites.some((s) => s.compare_series !== null);
  const showCompare = hasCompare && overlay;
  const { tick, slot, unit } = bucketFormat(item.bucket);
  const rows = siteRows(
    item.sites,
    (s) => s.series,
    (s) => s.compare_series,
    (p) => p.time,
    (p) => p.requests,
    (points) => points.reduce((n, p) => n + p.requests, 0),
    showCompare,
  );
  const series = siteSeries(item.sites, colors, showCompare, true);
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="text-sm font-medium">サイトごとの推移（{unit}）</h3>
        {hasCompare && (
          <label className="ml-auto flex cursor-pointer items-center gap-2 text-sm text-ink-2">
            <Checkbox checked={overlay} onCheckedChange={setOverlay} />
            比べる期間を重ねる
          </label>
        )}
      </div>
      <SeriesLegend sites={item.sites} colors={colors} showTotal>
        {showCompare && (
          <li className="flex items-center gap-1.5">
            <span className="w-4 border-t-2 border-dashed border-ink-3" style={{ opacity: COMPARE_OPACITY }} aria-hidden />
            比べる期間
          </li>
        )}
      </SeriesLegend>
      <DateLineChart
        rows={rows}
        series={series}
        title="リクエスト"
        format={formatNumber}
        axisFormat={formatCompact}
        tickFormat={tick}
        headFormat={slot}
      />
    </div>
  );
}

function Content({ item, colors }: { item: CrawlerItem; colors: Map<number, string> }) {
  const t = item.totals;
  return (
    <div className="min-w-0 space-y-5">
      <div className="flex flex-wrap gap-x-8 gap-y-3">
        <Stat label="リクエスト" value={formatNumber(t.requests)} size="sm" sub={formatCountChange(t.requests, item.compare_requests)} />
        <Stat label="判定なし" value={formatNumber(t.unverified_requests)} size="sm" />
        <Stat label="ブロック" value={formatNumber(t.blocked)} size="sm" />
        <Stat label="チャレンジ" value={formatNumber(t.challenged)} size="sm" />
      </div>

      <SiteSeries item={item} colors={colors} />

      <div className="space-y-2">
        <h3 className="text-sm font-medium">返したステータス</h3>
        <StatusTable statuses={item.statuses} />
      </div>

      <div className="space-y-2">
        <h3 className="text-sm font-medium">UA</h3>
        <Table className="table-fixed">
          <TableHeader>
            <TableRow>
              <TableHead>UA</TableHead>
              <TableHead className="w-32">ボット判定</TableHead>
              <TableHead className={`w-20 ${NUM}`}>回数</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {item.agents.map((a) => (
              <TableRow key={`${a.name}:${a.verified}`}>
                <AgentCell name={a.name} userAgent={a.user_agent} />
                <VerifiedCell verified={a.verified} />
                <TableCell className={NUM}>{formatNumber(a.requests)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}

export function CrawlerDialog({
  endpoint,
  query,
  open,
  colors,
  onClose,
}: {
  endpoint: string; // /api/access（デモは /api/demo/access）
  query: string; // 期間・比べる
  open: string | null; // 押した行の印
  colors: Map<number, string>;
  onClose: () => void;
}) {
  const url = open ? `${endpoint}/crawlers/item?${new URLSearchParams({ key: open })}&${query}` : null;
  const result = useData<CrawlerItem>(url);
  const item = result?.data;
  return (
    <Dialog open={open !== null} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{item?.title ?? ""}</DialogTitle>
          <DialogDescription>{item ? item.bots.join("、") : "クローラー"}</DialogDescription>
        </DialogHeader>
        <DialogResult result={result}>{(data) => <Content item={data} colors={colors} />}</DialogResult>
      </DialogContent>
    </Dialog>
  );
}
