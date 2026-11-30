"use client";

import { OpenButton } from "@/components/table-parts";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ACTIONS, verifiedLabel } from "@/lib/access-metrics";
import { formatNumber } from "@/lib/format";
import type { StatusCount } from "@/lib/types";
import { NUM } from "@/lib/utils";

// アクセスの画面の表とダイアログで共通に使う部品（docs/01_design/screen_design.md §9）

// UA のセル（短い名前と、その下に UA の全体）。open なら名前を押せる（行を押すと中身を開く表）
export function AgentCell({ name, userAgent, open = false }: { name: string; userAgent: string; open?: boolean }) {
  return (
    <TableCell title={userAgent || "UA なし"}>
      {open ? <OpenButton>{name}</OpenButton> : <div className="truncate font-medium">{name}</div>}
      <div className="truncate text-xs text-ink-3">{userAgent || "—"}</div>
    </TableCell>
  );
}

// ボット判定のセル。判定が無ければ薄い「—」
export function VerifiedCell({ verified }: { verified: string | null }) {
  return <TableCell className={verified === null ? "text-ink-3" : undefined}>{verifiedLabel(verified)}</TableCell>;
}

// 返したステータスの内訳の表
export function StatusTable({ statuses }: { statuses: StatusCount[] }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>ステータス</TableHead>
          <TableHead>対応</TableHead>
          <TableHead className={NUM}>回数</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {statuses.map((r) => (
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
