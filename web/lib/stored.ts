"use client";

import { useMemo, useSyncExternalStore } from "react";

// 画面の条件（期間・言語など）を、ブラウザ（localStorage）に保存する（docs/01_design/screen_design.md §1。2026-12-01 利用者の
// 決定。初めは画面の中だけに持っていて、画面を移る・読み込み直すと既定に戻った）。保存はそのブラウザだけで、サーバーには送らない。
// - 書き出した画面（静的な HTML）を読み込み直したときは、初めの描画（ハイドレーション）ではまだ読まず null を返し、すぐ後に読む。
//   画面は null のあいだ数字を取らない（既定の条件で取ってから、保存した条件で取り直す無駄を出さないため）
// - 保存できないブラウザの設定では、そのページを開いているあいだだけ覚える
// - 古い・選べなくなった値は、read で既定に戻す
// - ほかのタブで変えた条件は、開いている画面には映さない（見ている画面が勝手に変わらないように。次に開いたときに映る）

const PREFIX = "glance:";
const memory = new Map<string, string>(); // このページで保存した値（保存できないときも、画面を移るあいだは残る）
const listeners = new Set<() => void>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function readRaw(key: string): string | null {
  const kept = memory.get(key);
  if (kept !== undefined) return kept;
  try {
    return window.localStorage.getItem(PREFIX + key);
  } catch {
    return null;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function parse(raw: string | null): Record<string, unknown> {
  if (raw === null) return {};
  try {
    const value: unknown = JSON.parse(raw);
    return isRecord(value) ? value : {};
  } catch {
    return {};
  }
}

// 保存した値と、保存する関数。read は保存した値（壊れていれば空）を、画面の条件の形にそろえる（モジュールの関数を渡す）
export function useStored<T>(key: string, read: (stored: Record<string, unknown>) => T): [T | null, (next: T) => void] {
  const raw = useSyncExternalStore(
    subscribe,
    () => readRaw(key),
    () => undefined, // 書き出した HTML とハイドレーション（まだ読まない）
  );
  const value = useMemo(() => (raw === undefined ? null : read(parse(raw))), [raw, read]);
  function save(next: T) {
    const text = JSON.stringify(next);
    memory.set(key, text);
    try {
      window.localStorage.setItem(PREFIX + key, text);
    } catch {
      // 保存できなくても、このページを開いているあいだは memory で覚える
    }
    for (const listener of listeners) listener();
  }
  return [value, save];
}

// 保存した値を読むときの部品。形が違う・選べない値なら fallback
export function storedChoice<V extends string>(value: unknown, choices: readonly V[], fallback: V): V {
  return choices.find((c) => c === value) ?? fallback;
}

export function storedText(value: unknown, fallback: string): string {
  return typeof value === "string" ? value : fallback;
}

export function storedFlag(value: unknown, fallback: boolean): boolean {
  return typeof value === "boolean" ? value : fallback;
}
