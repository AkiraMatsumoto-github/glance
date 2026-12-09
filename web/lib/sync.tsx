"use client";

import { usePathname } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";
import type { SyncSource, SyncStatus } from "@/lib/types";

// 取り込み中のあいだ、様子を聞く間隔（終わってから数字を読み直すまでの遅れ。2026-12-01 利用者の決定で、10秒から縮めた。
// 聞くのは取り込み中だけで、応答は動いているソースの一覧だけなので軽い）
const POLL_MS = 3_000;

type SyncState = {
  running: SyncSource[]; // 取り込みが動いているソース
  finished: Record<SyncSource, number>; // ソースごとの、取り込みが終わった回数（画面を開いてから）。画面は、増えたら数字を読み直す
  request: () => void; // 取り込みを頼む（画面を移ったときと同じ。1日1回・10分の決まりで、まだのものだけ）
  refresh: (sources: SyncSource[]) => void; // 「更新」を押したとき。そのソースの、取り終えていない紐づけ（失敗したままのものなど）を取る
};

const NONE: Record<SyncSource, number> = { gsc: 0, bing: 0, cloudflare: 0, ga4: 0, buffer: 0 };
const SOURCES = Object.keys(NONE) as SyncSource[];

// ログイン後の画面の外（デモ）では、いつも「動いていない」。頼んでも何もしない
const SyncContext = createContext<SyncState>({ running: [], finished: NONE, request: () => undefined, refresh: () => undefined });

// 画面を開いたときの取り込み（docs/01_design/screen_design.md §1）。ログイン後の画面を開くたびに API に頼む。
// まだ取っていない紐づけがあれば、API が裏で取り込む（Search Console・Bing・GA4 は紐づけごとに1日1回、
// Cloudflare は前に取ってから10分たっていれば）。取り込み中なら、終わるまで様子を聞く。
// 数字を読み直すのは、API が返すソースごとの「終わった回数」が変わったとき（GA4 の「更新」は、今日を取り終えた所と、続けて
// 昨日を取り終えた所で1回ずつ変わる。今日の数字を、昨日を取り終えるまで待たせないため。2026-12-06 利用者の決定）。
// 様子はソースごとに持つ（SEO の画面は Search Console・Bing、アクセスの画面は Cloudflare、GA4 の画面は GA4 だけを見る）。
// 「更新」を押したときは、その画面のソースの、取り終えていない紐づけを取る（2026-11-30 利用者の決定。失敗した後に直しても、
// 10分・翌日まで取り直さなかった）。取り終えていれば、同じ数を取り直さない
export function SyncProvider({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [running, setRunning] = useState<SyncSource[]>([]);
  const [finished, setFinished] = useState(NONE);
  // API が前に返した、ソースごとの終わった回数。初めの応答は、数え始めにする（読み直さない）
  const seen = useRef<Record<SyncSource, number> | null>(null);
  // 送った順の番号と、合わせた応答の番号。後から届いた古い応答で上書きしない（POST と GET が行き違ったときなど）
  const sent = useRef(0);
  const applied = useRef(0);

  // API が返した様子に合わせる。終わった回数が前の応答から変わったソースは、こちらの終わった回数を増やす
  // （API を再起動すると0に戻るので、増えたときに限らない）
  const update = useCallback((id: number, status: SyncStatus) => {
    if (id < applied.current) return;
    applied.current = id;
    setRunning(status.running);
    const before = seen.current;
    seen.current = status.finished;
    if (before === null) return;
    const done = SOURCES.filter((s) => status.finished[s] !== before[s]);
    if (done.length > 0) {
      setFinished((prev) => {
        const counts = { ...prev };
        for (const s of done) counts[s] += 1;
        return counts;
      });
    }
  }, []);

  // 取り込みを頼む・様子を聞く。応答の様子に合わせる
  const call = useCallback(
    (path: string, init: Parameters<typeof api>[1]) => {
      const id = ++sent.current;
      api<SyncStatus>(path, init).then(
        (status) => update(id, status),
        () => undefined, // 頼めなくても、画面はそのまま使える（前に取り込んだ数字を出す）
      );
    },
    [update],
  );
  const request = useCallback(() => call("/api/sync", { method: "POST" }), [call]);
  const refresh = useCallback(
    (sources: SyncSource[]) => call("/api/sync/refresh", { method: "POST", json: { sources } }),
    [call],
  );

  // 画面を移るたびに頼む（サイトを紐づけた後に SEO の画面へ移ったときも、その場で取る）
  useEffect(() => {
    request();
  }, [pathname, request]);

  const active = running.length > 0;
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => call("/api/sync", { method: "GET" }), POLL_MS);
    return () => clearInterval(timer);
  }, [active, call]);

  return <SyncContext value={{ running, finished, request, refresh }}>{children}</SyncContext>;
}

// 画面が見るソースだけの、取り込みの様子と「更新」（SEO・アクセス・GA4 の画面で共通）。running はそのどれかが取り込み中か。
// refresh は「更新」を押した回数と、そのどれかの取り込みが終わった回数の和で、増えたら数字を読み直す。
// reload は「更新」を押したとき（数字を読み直し、取り終えていない取り込みも頼む）
export function useSync(sources: SyncSource[]) {
  const state = useContext(SyncContext);
  const [reloads, setReloads] = useState(0);
  return {
    running: sources.some((s) => state.running.includes(s)),
    refresh: reloads + sources.reduce((n, s) => n + state.finished[s], 0),
    reload: () => {
      setReloads((n) => n + 1);
      state.refresh(sources);
    },
  };
}
