"use client";

import type { ReactNode } from "react";

import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ACTIONS, verifiedLabel } from "@/lib/access-metrics";
import { formatNumber } from "@/lib/format";
import type { StatusCount } from "@/lib/types";
import { NUM, cn } from "@/lib/utils";

// アクセスの画面の表とダイアログで共通に使う部品（docs/01_design/screen_design.md §9）

// 押すと中身を開く行。行のどこを押しても開く（2026-11-29 利用者の依頼。名前だけのリンクにしない）。
// キーボードと読み上げのために、名前のセルにはボタンを置く。ボタンを押すと、行の onClick に伝わって開く
export const OPEN_ROW = "cursor-pointer hover:bg-hover has-[:focus-visible]:bg-hover";

export function OpenButton({ children }: { children: ReactNode }) {
  return (
    <button type="button" className="max-w-full truncate text-left font-medium outline-none">
      {children}
    </button>
  );
}

// 回数のセル。0 は薄くし、数のあるところに目が行くようにする
export function Count({ value, className }: { value: number; className?: string }) {
  return <TableCell className={cn(NUM, value === 0 && "text-ink-3", className)}>{formatNumber(value)}</TableCell>;
}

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

// ダイアログの中身。取っている間は「取得中…」、失敗したら理由を出す
export function DialogResult<T>({
  result,
  children,
}: {
  result: { data?: T; error?: string } | null;
  children: (data: T) => ReactNode;
}) {
  if (result === null) return <p className="py-6 text-center text-ink-3">取得中…</p>;
  if (result.error) return <p className="py-6 text-ink-2">{result.error}</p>;
  return result.data === undefined ? null : children(result.data);
}
