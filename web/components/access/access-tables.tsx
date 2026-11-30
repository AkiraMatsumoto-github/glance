"use client";

import { useState } from "react";

import { AgentCell, VerifiedCell } from "@/components/access/parts";
import { Section } from "@/components/section";
import { Segmented } from "@/components/segmented";
import {
  ChangeCell,
  Count,
  Empty,
  OPEN_ROW,
  OpenButton,
  type Order,
  OrderSwitch,
  sortByOrder,
  useExpand,
} from "@/components/table-parts";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatNumber } from "@/lib/format";
import type { AccessAgentRow, AccessItemKind, AccessPageRow } from "@/lib/types";
import { NUM } from "@/lib/utils";

// アクセスの画面の、1つのサイトの表（docs/01_design/screen_design.md §9）。UA・ページ（IP は取らない）。
// 怪しいかどうかは人が判断する（2026-11-29 利用者の決定）ので、印は付けず、並べ替えで目立たせるだけにする。
// 行を押すと中身（時間ごとの回数・返したステータス・ページなど）を出す

export function AgentTable({
  rows,
  hasCompare,
  onOpen,
}: {
  rows: AccessAgentRow[];
  hasCompare: boolean;
  onOpen: (kind: AccessItemKind, value: string) => void;
}) {
  const [order, setOrder] = useState<Order>("count");
  const [onlyUnverified, setOnlyUnverified] = useState(false);
  const activeOrder = hasCompare ? order : "count";
  const filtered = onlyUnverified ? rows.filter((r) => r.verified === null) : rows;
  const { shown, more } = useExpand(sortByOrder(filtered, activeOrder, (r) => r.requests, (r) => r.compare_requests));
  return (
    <Section
      title="UA"
      note="ブラウザやボットが名乗る名前。本物かどうかはボット判定で見る"
      controls={
        <>
          <Segmented
            label="絞り込み"
            options={[
              { value: "all", label: "すべて" },
              { value: "unverified", label: "判定なしだけ" },
            ]}
            value={onlyUnverified ? "unverified" : "all"}
            onChange={(v) => setOnlyUnverified(v === "unverified")}
          />
          {hasCompare && <OrderSwitch order={order} onChange={setOrder} />}
        </>
      }
    >
      {shown.length === 0 ? (
        <Empty>{activeOrder === "growth" ? "増えた UA はありません。" : "この期間のリクエストはありません。"}</Empty>
      ) : (
        <>
          <Table className="min-w-[860px] table-fixed">
            <TableHeader>
              <TableRow>
                <TableHead className="w-10 pl-4">#</TableHead>
                <TableHead>UA</TableHead>
                <TableHead className="w-36">ボット判定</TableHead>
                <TableHead className={`w-24 ${NUM}`}>リクエスト</TableHead>
                {hasCompare && <TableHead className={`w-24 ${NUM}`}>前と比べて</TableHead>}
                <TableHead className={`w-16 ${NUM}`}>403</TableHead>
                <TableHead className={`w-16 ${NUM}`}>404</TableHead>
                <TableHead className={`w-20 ${NUM}`}>ブロック</TableHead>
                <TableHead className={`w-24 ${NUM} pr-4`}>チャレンジ</TableHead>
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

type PageOrder = "errors" | "count";

export function PageTable({ rows, onOpen }: { rows: AccessPageRow[]; onOpen: (kind: AccessItemKind, value: string) => void }) {
  const [order, setOrder] = useState<PageOrder>("count");
  const errors = (r: AccessPageRow) => r.status_403 + r.status_404;
  const sorted =
    order === "count"
      ? [...rows].sort((a, b) => b.requests - a.requests)
      : rows.filter((r) => errors(r) > 0).sort((a, b) => errors(b) - errors(a));
  const { shown, more } = useExpand(sorted);
  return (
    <Section
      title="ページ"
      note="404 は無いページへのアクセス、403 はブロック・チャレンジ"
      controls={
        <Segmented
          label="並べ方"
          options={[
            { value: "errors", label: "404・403 が多い順" },
            { value: "count", label: "多い順" },
          ]}
          value={order}
          onChange={setOrder}
        />
      }
    >
      {shown.length === 0 ? (
        <Empty>{order === "errors" ? "404・403 を返したページはありません。" : "この期間のリクエストはありません。"}</Empty>
      ) : (
        <>
          <Table className="min-w-[640px] table-fixed">
            <TableHeader>
              <TableRow>
                <TableHead className="w-10 pl-4">#</TableHead>
                <TableHead>ページ</TableHead>
                <TableHead className={`w-24 ${NUM}`}>リクエスト</TableHead>
                <TableHead className={`w-20 ${NUM}`}>403</TableHead>
                <TableHead className={`w-20 ${NUM} pr-4`}>404</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shown.map((row, i) => (
                <TableRow key={row.path} className={OPEN_ROW} onClick={() => onOpen("page", row.path)}>
                  <TableCell className="pl-4 text-ink-3 tabular-nums">{i + 1}</TableCell>
                  <TableCell title={row.path}>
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
