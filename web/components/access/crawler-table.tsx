"use client";

import { useState } from "react";

import { AgentCell, StatusTable, VerifiedCell } from "@/components/access/parts";
import { DataDialog, DialogBlock } from "@/components/data-dialog";
import { Section } from "@/components/section";
import { SiteMatrix } from "@/components/site-matrix";
import { Segmented } from "@/components/segmented";
import { Stat } from "@/components/selectable-card";
import { SelectPrompt, selectedCounts } from "@/components/site-selection";
import { SiteTrend } from "@/components/trend-section";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { sitesQuery } from "@/lib/api";
import { bucketFormat, formatCountChange } from "@/lib/metrics";
import { formatCompact, formatNumber } from "@/lib/format";
import type { AccessCrawlers, CrawlerCounts, CrawlerItem } from "@/lib/types";
import { NUM } from "@/lib/utils";

// クローラー（docs/01_design/screen_design.md §9）。UA を Cloudflare Radar のボットの一覧で運営会社にまとめ、
// 行は運営会社、列は上のカードで選んだサイトと合計の表にする（2026-11-29 利用者の依頼。初めはサイトごとのカードだった）。
// 行を押すと、そのクローラーの中身（サイトごとの時間ごとの推移・返したステータス・UA）を、選んだサイトだけで出す

type CrawlerMetric = keyof CrawlerCounts;

const METRICS: { value: CrawlerMetric; label: string }[] = [
  { value: "requests", label: "リクエスト" },
  { value: "unverified_requests", label: "判定なし" },
  { value: "blocked", label: "ブロック" },
  { value: "challenged", label: "チャレンジ" },
];

export function CrawlerTable({
  data,
  sites,
  colors,
  hasCompare,
  onOpen,
}: {
  data: AccessCrawlers;
  sites: { site_id: number; name: string }[]; // 上のカードで選んだサイト（サイトの並び順）。列・合計・「前と比べて」に入れる
  colors: Map<number, string>;
  hasCompare: boolean;
  onOpen: (key: string) => void;
}) {
  const [metric, setMetric] = useState<CrawlerMetric>("requests");
  // 合計と「前と比べて」は、選んだサイトの数を足す（2026-11-30 利用者の依頼。初めは全サイトの合計で、カードの選択と連動していなかった）
  const sum = (counts: CrawlerCounts[]) => counts.reduce((n, c) => n + c[metric], 0);
  const rows = data.crawlers
    .map((row) => ({ row, mine: selectedCounts(row.sites, sites) }))
    // 選んだサイトに来ていないクローラーは出さない
    .filter(({ mine }) => mine.some((s) => s.requests > 0))
    .map(({ row, mine }) => ({ row, total: sum(mine), before: hasCompare ? sum(mine.flatMap((s) => s.compare ?? [])) : null }))
    // 選んだ指標の合計の多い順（同じなら API の並び）
    .sort((a, b) => b.total - a.total);
  return (
    <Section title="クローラー" controls={<Segmented label="指標" options={METRICS} value={metric} onChange={setMetric} />}>
      {sites.length === 0 ? (
        <SelectPrompt />
      ) : (
        <SiteMatrix
          head="クローラー"
          sites={sites}
          colors={colors}
          rows={rows}
          rowKey={({ row }) => row.key}
          label={({ row }) => ({ name: row.title, sub: row.bots.join("、") })}
          value={({ row }, siteId) => row.sites.find((s) => s.site_id === siteId)?.[metric] ?? 0}
          total={({ total }) => total}
          format={formatNumber}
          change={hasCompare ? ({ total, before }) => formatCountChange(total, before) : null}
          empty="この期間に来たクローラーはありません。"
          onOpen={({ row }) => onOpen(row.key)}
        />
      )}
    </Section>
  );
}

function Content({ item, colors }: { item: CrawlerItem; colors: Map<number, string> }) {
  const t = item.totals;
  const { tick, slot, unit } = bucketFormat(item.bucket);
  return (
    <div className="min-w-0 space-y-5">
      <div className="flex flex-wrap gap-x-8 gap-y-3">
        <Stat label="リクエスト" value={formatNumber(t.requests)} size="sm" sub={formatCountChange(t.requests, item.compare_requests)} />
        <Stat label="判定なし" value={formatNumber(t.unverified_requests)} size="sm" />
        <Stat label="ブロック" value={formatNumber(t.blocked)} size="sm" />
        <Stat label="チャレンジ" value={formatNumber(t.challenged)} size="sm" />
      </div>

      <SiteTrend
        title={`サイトごとの推移（${unit}）`}
        sites={item.sites}
        colors={colors}
        time={(p) => p.time}
        value={(p) => p.requests}
        chart={{ title: "リクエスト", format: formatNumber, axisFormat: formatCompact, tickFormat: tick, headFormat: slot }}
      />

      <DialogBlock title="返したステータス">
        <StatusTable statuses={item.statuses} />
      </DialogBlock>

      <DialogBlock title="UA">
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
      </DialogBlock>
    </div>
  );
}

export function CrawlerDialog({
  endpoint,
  query,
  sites,
  open,
  colors,
  onClose,
}: {
  endpoint: string; // /api/access（デモは /api/demo/access）
  query: string; // 期間・比べる
  sites: { site_id: number }[]; // 上のカードで選んだサイト。表と同じサイトの数を出す（2026-11-30 利用者の依頼）
  open: string | null; // 押した行の印
  colors: Map<number, string>;
  onClose: () => void;
}) {
  return (
    <DataDialog<CrawlerItem>
      url={open ? `${endpoint}/crawlers/item?${new URLSearchParams({ key: open })}&${sitesQuery(sites)}&${query}` : null}
      size="lg"
      title={(item) => item?.title ?? ""}
      description={(item) => (item ? item.bots.join("、") : "クローラー")}
      onClose={onClose}
    >
      {(item) => <Content item={item} colors={colors} />}
    </DataDialog>
  );
}
