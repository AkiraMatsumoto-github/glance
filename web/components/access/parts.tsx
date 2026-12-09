"use client";

import { NAME_CELL, OPEN_ROW, OpenButton, type SortColumn, SortHead, useSort } from "@/components/table-parts";
import { Table, TableBody, TableCell, TableHeader, TableRow } from "@/components/ui/table";
import { ACTIONS, verifiedLabel } from "@/lib/access-metrics";
import { formatNumber } from "@/lib/format";
import type { StatusCount } from "@/lib/types";
import { NUM } from "@/lib/utils";

// アクセスの画面の表とダイアログで共通に使う部品（docs/01_design/screen_design.md §9）

// UA のセル（短い名前と、その下に UA の全体）。open なら名前を押せる（行を押すと中身を開く表）
export function AgentCell({ name, userAgent, open = false }: { name: string; userAgent: string; open?: boolean }) {
  return (
    <TableCell className={NAME_CELL} title={userAgent || "UA なし"}>
      {open ? <OpenButton>{name}</OpenButton> : <div className="truncate font-medium">{name}</div>}
      <div className="truncate text-xs text-ink-3">{userAgent || "—"}</div>
    </TableCell>
  );
}

// ボット判定のセル。判定が無ければ薄い「—」
export function VerifiedCell({ verified }: { verified: string | null }) {
  return <TableCell className={verified === null ? "text-ink-3" : undefined}>{verifiedLabel(verified)}</TableCell>;
}

// 中身のダイアログの表も、見出しを押して並べ替える（初めは回数の多い順。table-parts.tsx の useSort）

const STATUS_COLUMNS: Record<string, SortColumn<StatusCount>> = {
  status: { value: (r) => r.status, first: "asc" },
  action: { value: (r) => (r.action ? ACTIONS[r.action] : null), first: "asc" },
  count: { value: (r) => r.count },
};

// 返したステータスの内訳の表
export function StatusTable({ statuses }: { statuses: StatusCount[] }) {
  const { sorter, sort } = useSort(STATUS_COLUMNS, "count");
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <SortHead column="status" sorter={sorter}>
            ステータス
          </SortHead>
          <SortHead column="action" sorter={sorter}>
            対応
          </SortHead>
          <SortHead column="count" sorter={sorter} className={NUM}>
            回数
          </SortHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {sort(statuses).map((r) => (
          <TableRow key={`${r.status}:${r.action}`}>
            <TableCell className="tabular-nums">{r.status}</TableCell>
            <TableCell>{r.action ? ACTIONS[r.action] : "—"}</TableCell>
            <TableCell className={NUM}>{formatNumber(r.count)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

type AgentCount = { name: string; user_agent: string; verified: string | null; requests: number };

const AGENT_COLUMNS: Record<string, SortColumn<AgentCount>> = {
  name: { value: (a) => a.name, first: "asc" },
  verified: { value: (a) => a.verified, first: "asc" },
  requests: { value: (a) => a.requests },
};

// 中身のダイアログの、来た UA の表（UA・ページ・クローラーの中身で共通。サイト別の UA の表と同じ形）。
// onOpen があれば、行を押すとその UA の中身に移る
export function AgentCountTable<A extends AgentCount>({
  agents,
  rowKey,
  onOpen,
}: {
  agents: A[];
  rowKey: (agent: A) => string;
  onOpen?: (agent: A) => void;
}) {
  const { sorter, sort } = useSort<A>(AGENT_COLUMNS, "requests");
  return (
    <Table className="table-fixed">
      <TableHeader>
        <TableRow>
          <SortHead column="name" sorter={sorter}>
            UA
          </SortHead>
          <SortHead column="verified" sorter={sorter} className="w-32">
            ボット判定
          </SortHead>
          <SortHead column="requests" sorter={sorter} className={`w-20 ${NUM}`}>
            回数
          </SortHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {sort(agents).map((a) => (
          <TableRow key={rowKey(a)} className={onOpen && OPEN_ROW} onClick={onOpen && (() => onOpen(a))}>
            <AgentCell name={a.name} userAgent={a.user_agent} open={onOpen !== undefined} />
            <VerifiedCell verified={a.verified} />
            <TableCell className={NUM}>{formatNumber(a.requests)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
