"use client";

import { AgentCell, StatusTable, VerifiedCell } from "@/components/access/parts";
import { DataDialog, DialogBlock } from "@/components/data-dialog";
import { OPEN_ROW } from "@/components/table-parts";
import { Stat } from "@/components/selectable-card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { verifiedLabel } from "@/lib/access-metrics";
import { bucketFormat, formatCountChange } from "@/lib/metrics";
import { formatNumber } from "@/lib/format";
import type { Bucket, AccessItem, AccessItemKind } from "@/lib/types";
import { NUM } from "@/lib/utils";

// 表の行（UA・ページ）を押したときの中身（docs/01_design/screen_design.md §9）。
// 回数・時間ごとの回数・返したステータスの内訳と、UA なら来たページ、ページなら来た UA

export type OpenItem = { kind: AccessItemKind; value: string };

// 時間ごとの回数の小さな棒。区切りごとに薄い枠を敷き、0 の区切りも空いた枠として見せる（棒を詰めない。2026-11-29 利用者の指摘）。
// 値は読み上げ用に、いちばん多い区切りを文で添える
function Bars({ item, bucket }: { item: AccessItem; bucket: Bucket }) {
  const max = Math.max(1, ...item.series.map((p) => p.requests));
  const peak = item.series.reduce((a, b) => (b.requests > a.requests ? b : a), item.series[0]);
  const { slot } = bucketFormat(bucket);
  const label = peak ? `いちばん多いのは ${slot(peak.time)} の ${formatNumber(peak.requests)} 回` : "リクエストなし";
  return (
    <div>
      <div className="flex h-16 gap-1" role="img" aria-label={label}>
        {item.series.map((p) => (
          <div
            key={p.time}
            className="flex min-w-0 flex-1 items-end rounded-t-sm bg-hover"
            title={`${slot(p.time)}　${formatNumber(p.requests)} 回`}
          >
            <div
              className="w-full rounded-t-sm bg-ink-3"
              style={{ height: `${Math.max(p.requests ? 4 : 0, (p.requests / max) * 100)}%` }}
            />
          </div>
        ))}
      </div>
      {item.series.length > 0 && (
        <div className="mt-1 flex justify-between text-xs text-ink-3">
          <span>{slot(item.series[0].time)}</span>
          <span>{slot(item.series[item.series.length - 1].time)}</span>
        </div>
      )}
    </div>
  );
}

function Content({ item, bucket, onOpen }: { item: AccessItem; bucket: Bucket; onOpen: (next: OpenItem) => void }) {
  const t = item.totals;
  const { slot, unit } = bucketFormat(bucket);
  return (
    <div className="min-w-0 space-y-5">
      <div className="flex flex-wrap gap-x-8 gap-y-3">
        <Stat label="リクエスト" value={formatNumber(t.requests)} size="sm" sub={formatCountChange(t.requests, item.compare_requests)} />
        <Stat label="4xx" value={formatNumber(t.status_4xx)} size="sm" />
        <Stat label="ブロック" value={formatNumber(t.blocked)} size="sm" />
        <Stat label="チャレンジ" value={formatNumber(t.challenged)} size="sm" />
      </div>
      {/* 選んだ期間の中で、最初と最後にリクエストが来た区切り（1時間・1日）。最後を見れば、今も来ているかがわかる */}
      <div className="flex flex-wrap gap-x-8 gap-y-3">
        <Stat label="最初に来た" value={slot(item.first_seen)} size="sm" />
        <Stat label="最後に来た" value={slot(item.last_seen)} size="sm" />
      </div>

      <DialogBlock title={`${unit}の回数`}>
        <Bars item={item} bucket={bucket} />
      </DialogBlock>

      {item.statuses.length > 0 && (
        <DialogBlock title="返したステータス">
          <StatusTable statuses={item.statuses} />
        </DialogBlock>
      )}

      {item.agents.length > 0 && (
        <DialogBlock title="UA">
          {/* サイト別の UA の表と同じ形。行を押すと、その UA の中身に移る */}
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
                <TableRow key={a.key} className={OPEN_ROW} onClick={() => onOpen({ kind: "agent", value: a.key })}>
                  <AgentCell name={a.name} userAgent={a.user_agent} open />
                  <VerifiedCell verified={a.verified} />
                  <TableCell className={NUM}>{formatNumber(a.requests)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </DialogBlock>
      )}

      {item.pages.length > 0 && (
        <DialogBlock title="ページ">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>ページ</TableHead>
                <TableHead>ステータス</TableHead>
                <TableHead className={NUM}>回数</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {item.pages.map((p) => (
                <TableRow key={`${p.path}:${p.status}`}>
                  <TableCell className="whitespace-normal break-all">{p.path}</TableCell>
                  <TableCell className="tabular-nums">{p.status}</TableCell>
                  <TableCell className={NUM}>{formatNumber(p.requests)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </DialogBlock>
      )}

    </div>
  );
}

export function ItemDialog({
  baseUrl,
  query,
  bucket,
  open,
  onOpen,
  onClose,
}: {
  baseUrl: string; // …/sites/{id}
  query: string; // 期間・比べる
  bucket: Bucket;
  open: OpenItem | null;
  onOpen: (next: OpenItem) => void;
  onClose: () => void;
}) {
  return (
    <DataDialog<AccessItem>
      url={open ? `${baseUrl}/item?${new URLSearchParams({ kind: open.kind, value: open.value })}&${query}` : null}
      size="md"
      title={(item) => item?.title ?? open?.value ?? ""}
      description={(item) =>
        open?.kind === "agent" ? (item?.verified ? `UA（ボット判定: ${verifiedLabel(item.verified)}）` : "UA") : "ページ"
      }
      onClose={onClose}
    >
      {(item) => <Content item={item} bucket={bucket} onOpen={onOpen} />}
    </DataDialog>
  );
}
