"use client";

import { type ReactNode, useState } from "react";

import { AgentCell, Count, OPEN_ROW, OpenButton, VerifiedCell } from "@/components/access/parts";
import { Section } from "@/components/section";
import { Segmented } from "@/components/segmented";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatCountChange, growth } from "@/lib/access-metrics";
import { formatNumber } from "@/lib/format";
import type { AccessAgentRow, AccessItemKind, AccessPageRow } from "@/lib/types";
import { NUM } from "@/lib/utils";

// アクセスの画面の、1つのサイトの表（docs/01_design/screen_design.md §9）。UA・ページ（IP は取らない）。
// 怪しいかどうかは人が判断する（2026-11-29 利用者の決定）ので、印は付けず、並べ替えで目立たせるだけにする。
// 行を押すと中身（時間ごとの回数・返したステータス・ページなど）を出す

const LIMIT = 20; // 初めに出す件数。「もっと見る」で API が返した全部（100件まで）

type Order = "count" | "growth";

// 上位20件と「もっと見る」
function useExpand<T>(rows: T[]) {
  const [expanded, setExpanded] = useState(false);
  const more =
    rows.length > LIMIT ? (
      <div className="border-t px-4 py-2">
        <Button variant="ghost" size="sm" onClick={() => setExpanded(!expanded)}>
          {expanded ? `上位${LIMIT}件に戻す` : `もっと見る（${rows.length}件まで）`}
        </Button>
      </div>
    ) : null;
  return { shown: expanded ? rows : rows.slice(0, LIMIT), more };
}

function sortRows<T extends { requests: number; compare_requests: number | null }>(rows: T[], order: Order): T[] {
  if (order === "count") return [...rows].sort((a, b) => b.requests - a.requests);
  // 増えた順は差の大きい順。比べる期間に無かったもの（新しい）も、今の数を差として入れる。増えていないものは出さない
  return rows.filter((r) => growth(r.requests, r.compare_requests) > 0).sort(
    (a, b) => growth(b.requests, b.compare_requests) - growth(a.requests, a.compare_requests),
  );
}

function OrderSwitch({ order, onChange }: { order: Order; onChange: (o: Order) => void }) {
  return (
    <Segmented
      label="並べ方"
      options={[
        { value: "count", label: "多い順" },
        { value: "growth", label: "増えた順" },
      ]}
      value={order}
      onChange={onChange}
    />
  );
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="px-4 py-6 text-ink-3">{children}</p>;
}

function Change({ row }: { row: { requests: number; compare_requests: number | null } }) {
  return <TableCell className={`${NUM} text-ink-2`}>{formatCountChange(row.requests, row.compare_requests) ?? "—"}</TableCell>;
}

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
  const { shown, more } = useExpand(sortRows(filtered, activeOrder));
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
                  {hasCompare && <Change row={row} />}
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
  const [order, setOrder] = useState<PageOrder>("errors");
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
