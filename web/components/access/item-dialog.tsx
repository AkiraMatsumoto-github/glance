"use client";

import type { ReactNode } from "react";

import { Stat } from "@/components/selectable-card";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatCountChange, verifiedLabel } from "@/lib/access-metrics";
import { formatClock, formatDateTime, formatDaySlot, formatHourSlot, formatNumber } from "@/lib/format";
import type { AccessItem, AccessItemKind, StatusRun } from "@/lib/types";
import { useData } from "@/lib/use-data";

// 表の行（IP・名前・ページ）を押したときの中身（docs/01_design/screen_design.md §9）。
// IP は、時刻順の返し方のまとめを出す。チャレンジの後にふつうに見られていれば通った、来なくなっていれば諦めた、と
// 人が見て判断できるようにする（通ったかどうかは Free プランの API では取れない）。Glance は言い切らない

const NUM = "text-right tabular-nums";

export type OpenItem = { kind: AccessItemKind; value: string };

const ACTIONS: Record<NonNullable<StatusRun["action"]>, string> = { block: "ブロック", challenge: "チャレンジを出した" };

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="space-y-2">
      <h3 className="text-sm font-medium">{title}</h3>
      {children}
    </div>
  );
}

// 時間ごとの回数の小さな棒。値は読み上げ用に、いちばん多い区切りを文で添える
function Bars({ item, hourly }: { item: AccessItem; hourly: boolean }) {
  const max = Math.max(1, ...item.series.map((p) => p.requests));
  const peak = item.series.reduce((a, b) => (b.requests > a.requests ? b : a), item.series[0]);
  const slot = hourly ? formatHourSlot : formatDaySlot;
  const label = peak ? `いちばん多いのは ${slot(peak.time)} の ${formatNumber(peak.requests)} 回` : "リクエストなし";
  return (
    <div>
      <div className="flex h-16 items-end gap-px" role="img" aria-label={label}>
        {item.series.map((p) => (
          <div
            key={p.time}
            className="min-w-0 flex-1 rounded-t-sm bg-ink-3"
            style={{ height: `${Math.max(p.requests ? 4 : 0, (p.requests / max) * 100)}%` }}
            title={`${slot(p.time)}　${formatNumber(p.requests)} 回`}
          />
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

function Content({ item, hourly, onOpen }: { item: AccessItem; hourly: boolean; onOpen: (next: OpenItem) => void }) {
  const t = item.totals;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-x-8 gap-y-3">
        <Stat label="リクエスト" value={formatNumber(t.requests)} size="sm" sub={formatCountChange(t.requests, item.compare_requests)} />
        <Stat label="4xx" value={formatNumber(t.status_4xx)} size="sm" />
        <Stat label="ブロック" value={formatNumber(t.blocked)} size="sm" />
        <Stat label="チャレンジ（出した数）" value={formatNumber(t.challenged)} size="sm" />
      </div>
      <p className="-mt-2 text-sm text-ink-2 tabular-nums">
        この期間に来たのは {formatDateTime(item.first_seen)}〜{formatDateTime(item.last_seen)}
      </p>

      <Block title={hourly ? "1時間ごとの回数" : "1日ごとの回数"}>
        <Bars item={item} hourly={hourly} />
      </Block>

      {item.runs.length > 0 && (
        <Block title="返したステータス（時刻順のまとめ）">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>時刻</TableHead>
                <TableHead>ステータス</TableHead>
                <TableHead>Cloudflare</TableHead>
                <TableHead className={NUM}>回数</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {item.runs.map((r) => (
                <TableRow key={`${r.start}:${r.status}:${r.action}`}>
                  <TableCell className="tabular-nums">
                    {formatClock(r.start)}〜{formatClock(r.end)}
                  </TableCell>
                  <TableCell className="tabular-nums">{r.status}</TableCell>
                  <TableCell>{r.action ? ACTIONS[r.action] : "—"}</TableCell>
                  <TableCell className={NUM}>{formatNumber(r.count)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="text-xs text-ink-3">
            チャレンジの後に同じ IP へふつうに返していれば、確認を通ったと見られます。来なくなっていれば、諦めたと見られます。
          </p>
        </Block>
      )}

      {item.statuses.length > 0 && (
        <Block title="返したステータス">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>ステータス</TableHead>
                <TableHead>Cloudflare</TableHead>
                <TableHead className={NUM}>回数</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {item.statuses.map((r) => (
                <TableRow key={`${r.status}:${r.action}`}>
                  <TableCell className="tabular-nums">{r.status}</TableCell>
                  <TableCell>{r.action ? ACTIONS[r.action] : "—"}</TableCell>
                  <TableCell className={NUM}>{formatNumber(r.count)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Block>
      )}

      {item.agents.length > 0 && (
        <Block title={item.kind === "page" ? "来た名前（UA）" : "名乗った名前（UA）"}>
          <ul className="space-y-2">
            {item.agents.map((a) => (
              <li key={`${a.name}:${a.verified}`} className="text-sm">
                <span className="font-medium">{a.name}</span>
                {a.verified && <span className="ml-2 text-xs text-ink-2">ボット判定: {verifiedLabel(a.verified)}</span>}
                <span className="ml-2 text-xs text-ink-3 tabular-nums">{formatNumber(a.requests)} 回</span>
                <div className="break-all text-xs text-ink-3">{a.user_agent || "UA なし"}</div>
              </li>
            ))}
          </ul>
        </Block>
      )}

      {item.ips.length > 0 && (
        <Block title={item.kind === "page" ? "来た IP（多いもの）" : "この名前で来た IP"}>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>IP</TableHead>
                <TableHead>国</TableHead>
                <TableHead className={NUM}>回数</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {item.ips.map((ip) => (
                <TableRow key={ip.ip}>
                  <TableCell>
                    <button
                      type="button"
                      onClick={() => onOpen({ kind: "ip", value: ip.ip })}
                      className="font-medium underline-offset-4 hover:underline focus-visible:underline"
                    >
                      {ip.ip}
                    </button>
                  </TableCell>
                  <TableCell>{ip.country}</TableCell>
                  <TableCell className={NUM}>{formatNumber(ip.requests)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Block>
      )}

      {item.pages.length > 0 && (
        <Block title="ページ">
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
                  <TableCell className="break-all">{p.path}</TableCell>
                  <TableCell className="tabular-nums">{p.status}</TableCell>
                  <TableCell className={NUM}>{formatNumber(p.requests)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Block>
      )}

      {item.kind === "ip" && (
        // 送り元の会社（ASN）は Free プランでは取れないので、外のサイトで調べる
        <a
          href={`https://ipinfo.io/${encodeURIComponent(item.value)}`}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-block text-sm font-medium underline underline-offset-4"
        >
          この IP の持ち主を調べる（外のサイトで開く）
        </a>
      )}
    </div>
  );
}

export function ItemDialog({
  baseUrl,
  query,
  hourly,
  open,
  onOpen,
  onClose,
}: {
  baseUrl: string; // …/sites/{id}
  query: string; // 期間・比べる
  hourly: boolean;
  open: OpenItem | null;
  onOpen: (next: OpenItem) => void;
  onClose: () => void;
}) {
  const url = open ? `${baseUrl}/item?${new URLSearchParams({ kind: open.kind, value: open.value })}&${query}` : null;
  const result = useData<AccessItem>(url);
  const item = result?.data;
  return (
    <Dialog open={open !== null} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle className="break-all">{item?.title ?? open?.value ?? ""}</DialogTitle>
          <DialogDescription>
            {open?.kind === "agent"
              ? item
                ? `名乗っている名前（UA）。ボット判定: ${verifiedLabel(item.verified)}`
                : "名乗っている名前（UA）"
              : open?.kind === "page"
                ? "ページ"
                : "IP アドレス"}
          </DialogDescription>
        </DialogHeader>
        {result === null ? (
          <p className="py-6 text-center text-ink-3">取得中…</p>
        ) : result.error ? (
          <p className="py-6 text-ink-2">{result.error}</p>
        ) : (
          item && <Content item={item} hourly={hourly} onOpen={onOpen} />
        )}
      </DialogContent>
    </Dialog>
  );
}
