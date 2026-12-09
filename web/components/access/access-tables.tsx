"use client";

import { useState } from "react";

import { AgentCell, VerifiedCell } from "@/components/access/parts";
import { Section } from "@/components/section";
import { Segmented } from "@/components/segmented";
import {
  CHANGE_SORT_TITLE,
  ChangeCell,
  Count,
  Empty,
  FIT_ON_PHONE,
  NAME_CELL,
  OPEN_ROW,
  OpenButton,
  type SortColumn,
  SortHead,
  useExpand,
  useSort,
} from "@/components/table-parts";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatNumber } from "@/lib/format";
import { changeValue } from "@/lib/metrics";
import type { AccessAgentRow, AccessItemKind, AccessPageRow } from "@/lib/types";
import { NUM, cn } from "@/lib/utils";

// アクセスの画面の、1つのサイトの表（docs/01_design/screen_design.md §9）。UA・ページ（IP は取らない）。
// 怪しいかどうかは人が判断する（2026-11-29 利用者の決定）ので、印は付けず、並べ替えで目立たせるだけにする。
// 見出しを押すと、その列で並べ替える（初めはリクエストの多い順。table-parts.tsx の useSort）。
// 行を押すと中身（時間ごとの回数・返したステータス・ページなど）を出す

const AGENT_COLUMNS: Record<string, SortColumn<AccessAgentRow>> = {
  name: { value: (r) => r.name, first: "asc" },
  verified: { value: (r) => r.verified, first: "asc" },
  requests: { value: (r) => r.requests },
  status_403: { value: (r) => r.status_403 },
  status_404: { value: (r) => r.status_404 },
  blocked: { value: (r) => r.blocked },
  challenged: { value: (r) => r.challenged },
};

export function AgentTable({
  rows,
  hasCompare,
  onOpen,
}: {
  rows: AccessAgentRow[];
  hasCompare: boolean;
  onOpen: (kind: AccessItemKind, value: string) => void;
}) {
  const [onlyUnverified, setOnlyUnverified] = useState(false);
  // 「前と比べて」は、比べるときだけ並べられる（比べるのをやめたら、初めの並びに戻る）
  const columns = hasCompare
    ? { ...AGENT_COLUMNS, change: { value: (r: AccessAgentRow) => changeValue(r.requests, r.compare_requests) } }
    : AGENT_COLUMNS;
  const { sorter, sort } = useSort(columns, "requests");
  const filtered = onlyUnverified ? rows.filter((r) => r.verified === null) : rows;
  const { shown, more } = useExpand(sort(filtered));
  return (
    <Section
      title="UA"
      note="ブラウザやボットが名乗る名前。本物かどうかはボット判定で見る"
      controls={
        <Segmented
          label="絞り込み"
          options={[
            { value: "all", label: "すべて" },
            { value: "unverified", label: "判定なしだけ" },
          ]}
          value={onlyUnverified ? "unverified" : "all"}
          onChange={(v) => setOnlyUnverified(v === "unverified")}
        />
      }
    >
      {shown.length === 0 ? (
        <Empty>この期間のリクエストはありません。</Empty>
      ) : (
        <>
          <Table className={cn("min-w-[860px] table-fixed", FIT_ON_PHONE)}>
            <TableHeader>
              <TableRow>
                <TableHead className="w-10 pl-4">#</TableHead>
                <SortHead column="name" sorter={sorter}>
                  UA
                </SortHead>
                <SortHead column="verified" sorter={sorter} className="w-36">
                  ボット判定
                </SortHead>
                <SortHead column="requests" sorter={sorter} className={`w-24 ${NUM}`}>
                  リクエスト
                </SortHead>
                {hasCompare && (
                  <SortHead column="change" sorter={sorter} className={`w-24 ${NUM}`} title={CHANGE_SORT_TITLE}>
                    前と比べて
                  </SortHead>
                )}
                <SortHead column="status_403" sorter={sorter} className={`w-16 ${NUM}`}>
                  403
                </SortHead>
                <SortHead column="status_404" sorter={sorter} className={`w-16 ${NUM}`}>
                  404
                </SortHead>
                <SortHead column="blocked" sorter={sorter} className={`w-20 ${NUM}`}>
                  ブロック
                </SortHead>
                <SortHead column="challenged" sorter={sorter} className={`w-24 ${NUM} pr-4`}>
                  チャレンジ
                </SortHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shown.map((row, i) => (
                <TableRow key={row.key} className={OPEN_ROW} onClick={() => onOpen("agent", row.key)}>
                  <TableCell className="pl-4 text-ink-3 tabular-nums">{i + 1}</TableCell>
                  <AgentCell name={row.name} userAgent={row.user_agent} open />
                  <VerifiedCell verified={row.verified} />
                  <TableCell className={NUM}>{formatNumber(row.requests)}</TableCell>
                  {hasCompare && <ChangeCell now={row.requests} before={row.compare_requests} />}
                  <Count value={row.status_403} />
                  <Count value={row.status_404} />
                  <Count value={row.blocked} />
                  <Count value={row.challenged} className="pr-4" />
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {more}
        </>
      )}
    </Section>
  );
}

const PAGE_COLUMNS: Record<string, SortColumn<AccessPageRow>> = {
  path: { value: (r) => r.path, first: "asc" },
  requests: { value: (r) => r.requests },
  status_403: { value: (r) => r.status_403 },
  status_404: { value: (r) => r.status_404 },
};

// 404 は無いページへのアクセス、403 はブロック・チャレンジ。404・403 の多いページは、その列の見出しを押して並べる
// （2026-12-01 から。初めは「404・403 が多い順」の切り替えだった）
export function PageTable({ rows, onOpen }: { rows: AccessPageRow[]; onOpen: (kind: AccessItemKind, value: string) => void }) {
  const { sorter, sort } = useSort(PAGE_COLUMNS, "requests");
  const { shown, more } = useExpand(sort(rows));
  return (
    <Section title="ページ" note="404 は無いページへのアクセス、403 はブロック・チャレンジ">
      {shown.length === 0 ? (
        <Empty>この期間のリクエストはありません。</Empty>
      ) : (
        <>
          <Table className={cn("min-w-[640px] table-fixed", FIT_ON_PHONE)}>
            <TableHeader>
              <TableRow>
                <TableHead className="w-10 pl-4">#</TableHead>
                <SortHead column="path" sorter={sorter}>
                  ページ
                </SortHead>
                <SortHead column="requests" sorter={sorter} className={`w-24 ${NUM}`}>
                  リクエスト
                </SortHead>
                <SortHead column="status_403" sorter={sorter} className={`w-20 ${NUM}`}>
                  403
                </SortHead>
                <SortHead column="status_404" sorter={sorter} className={`w-20 ${NUM} pr-4`}>
                  404
                </SortHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shown.map((row, i) => (
                <TableRow key={row.path} className={OPEN_ROW} onClick={() => onOpen("page", row.path)}>
                  <TableCell className="pl-4 text-ink-3 tabular-nums">{i + 1}</TableCell>
                  <TableCell className={NAME_CELL} title={row.path}>
                    <OpenButton>{row.path}</OpenButton>
                  </TableCell>
                  <TableCell className={NUM}>{formatNumber(row.requests)}</TableCell>
                  <Count value={row.status_403} />
                  <Count value={row.status_404} className="pr-4" />
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {more}
        </>
      )}
    </Section>
  );
}
