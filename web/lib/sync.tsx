"use client";

import { usePathname } from "next/navigation";
import { createContext, useContext, useEffect, useState } from "react";

import { api } from "@/lib/api";
import type { SyncStatus } from "@/lib/types";

// 取り込み中のあいだ、様子を聞く間隔
const POLL_MS = 10_000;

type SyncState = {
  running: boolean; // 取り込みが動いているか
  finished: number; // 取り込みが終わった回数。SEO の画面は、増えたら数字を読み直す
};

// ログイン後の画面の外（デモ）では、いつも「動いていない」
const SyncContext = createContext<SyncState>({ running: false, finished: 0 });

// 画面を開いたときの取り込み（docs/01_design/screen_design.md §1）。ログイン後の画面を開くたびに API に頼む。
// 今日まだ取っていない紐づけがあれば、API が裏で取り込む（1日に何回頼んでも、紐づけごとに1回だけ）。
// 取り込み中なら、終わるまで様子を聞く
export function SyncProvider({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [running, setRunning] = useState(false);
  const [finished, setFinished] = useState(0);

  // 画面を移るたびに頼む（サイトを紐づけた後に SEO の画面へ移ったときも、その場で取る）
  useEffect(() => {
    let cancelled = false;
    api<SyncStatus>("/api/sync", { method: "POST" }).then(
      (status) => {
        if (!cancelled && status.running) setRunning(true);
      },
      () => undefined, // 頼めなくても、画面はそのまま使える（前に取り込んだ数字を出す）
    );
    return () => {
      cancelled = true;
    };
  }, [pathname]);

  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => {
      api<SyncStatus>("/api/sync").then(
        (status) => {
          if (status.running) return;
          setRunning(false);
          setFinished((n) => n + 1);
        },
        () => undefined,
      );
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [running]);

  return <SyncContext value={{ running, finished }}>{children}</SyncContext>;
}

export function useSync(): SyncState {
  return useContext(SyncContext);
}
