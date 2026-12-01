"use client";

import { useState } from "react";

import { DataDialog, DialogBlock } from "@/components/data-dialog";
import { RowList } from "@/components/ga4/rows-table";
import { Stat } from "@/components/selectable-card";
import { type Order, OrderSwitch } from "@/components/table-parts";
import { SiteTrend } from "@/components/trend-section";
import { selectedUrl } from "@/lib/api";
import { formatCompact, formatNumber } from "@/lib/format";
import { formatMetricChange, formatSeconds, secondsPerSession, trendTick } from "@/lib/ga4-metrics";
import { bucketFormat, formatCountChange } from "@/lib/metrics";
import type { FlowItem, FlowKind } from "@/lib/types";

// チャネル・参照元/メディアの行を押したときの中身（docs/01_design/screen_design.md §10）。作りはアクセスのクローラーの中身と同じで、
// 合計の数（PV・セッション・滞在時間）・サイトごとの推移と、そこから入ったランディングページの表。
// どれも上のカードで選んだサイトだけで出す（表と同じサイトの数。2026-11-30 利用者の依頼）

export type OpenFlow = { kind: FlowKind; key: string };

const KIND_LABELS: Record<FlowKind, string> = { channel: "チャネル", source_medium: "参照元/メディア" };

function Content({ item, colors }: { item: FlowItem; colors: Map<number, string> }) {
  const [order, setOrder] = useState<Order>("count");
  const t = item.totals;
  const before = item.compare_totals;
  const hasCompare = before !== null;
  // 目盛りは、1時間ごとでも日付（何日にもまたがるため。1日の中だけ（今日）は時刻。GA4 の推移と同じ）
  const { slot, unit } = bucketFormat(item.bucket);
  const tick = trendTick(item.bucket, item.sites[0]?.series.map((p) => p.time) ?? []);
  return (
    <div className="min-w-0 space-y-5">
      <div className="flex flex-wrap gap-x-8 gap-y-3">
        <Stat label="PV" value={formatNumber(t.page_views)} size="sm" sub={formatCountChange(t.page_views, before?.page_views)} />
        <Stat label="セッション" value={formatNumber(t.sessions)} size="sm" sub={formatCountChange(t.sessions, before?.sessions)} />
        <Stat
          label="滞在時間（平均）"
          value={formatSeconds(secondsPerSession(t))}
          size="sm"
          sub={formatMetricChange(t, before, "engagement_time")}
        />
      </div>

      <SiteTrend
        title={`サイトごとの推移（${unit}）`}
        sites={item.sites}
        colors={colors}
        time={(p) => p.time}
        value={(p) => p.sessions}
        chart={{ title: "セッション", format: formatNumber, axisFormat: formatCompact, tickFormat: tick, headFormat: slot }}
      />

      <DialogBlock title="ランディングページ" controls={hasCompare && <OrderSwitch order={order} onChange={setOrder} />}>
        <RowList
          kind="landing"
          rows={item.landing}
          order={hasCompare ? order : "count"}
          sites={item.sites}
          colors={colors}
          hasCompare={hasCompare}
          showSite={item.sites.length > 1}
        />
      </DialogBlock>
    </div>
  );
}

export function FlowDialog({
  endpoint,
  query,
  sites,
  open,
  colors,
  onClose,
}: {
  endpoint: string; // /api/ga4（デモは /api/demo/ga4）
  query: string; // 画面全体の条件（期間・言語など）と区切り
  sites: { site_id: number }[]; // 上のカードで選んだサイト
  open: OpenFlow | null;
  colors: Map<number, string>;
  onClose: () => void;
}) {
  return (
    <DataDialog<FlowItem>
      url={open ? selectedUrl(`${endpoint}/flows/item`, { kind: open.kind, key: open.key }, sites, query) : null}
      size="xl"
      title={() => open?.key ?? ""}
      description={() => (open ? KIND_LABELS[open.kind] : "")}
      onClose={onClose}
    >
      {(item) => <Content item={item} colors={colors} />}
    </DataDialog>
  );
}
