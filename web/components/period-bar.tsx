"use client";

import { Popover } from "@base-ui/react/popover";
import { CalendarDays, ChevronLeft, ChevronRight, Funnel, LoaderCircle, RefreshCw } from "lucide-react";
import { type ReactNode, useState } from "react";

import { BarLeading, LabeledSelect, Select } from "@/components/page-bar";
import { usePullRefresh } from "@/components/pull-refresh";
import { Button } from "@/components/ui/button";
import { useStored } from "@/lib/stored";
import type { CompareName } from "@/lib/types";

// 期間で数える画面（SEO・GA4・アクセス）の固定バー（docs/01_design/screen_design.md §1）。GA4 のアプリにならい
// （2026-12-03 利用者の決定）、カレンダーの印つきの期間の選択、‹ ›（期間を長さずつ前後に動かす）とその間の期間の日付、
// フィルターの印を並べ、右端に「更新」。いつまでのデータか・比べる期間の日付・日数は出さない。
// フィルターの印を押すと、比べる期間と、画面ごとの絞り込み（filters。GA4 の言語・ランディングページなしを除く、SNS のすべて・X・Threads）を出す。
// 画面ごとの操作は、左端（leading。SEO の Google/Bing、GA4 のリアルタイム/レポート）に置く。
// 入りきらないときは折り返す。PC は期間の操作をまとめて詰め、スマホは1つずつ折り返す（‹ 日付 › はまとめて）。
// スマホは、期間の操作と「更新」を1行に収める（2026-12-03 利用者の決定）。そのため、カレンダーの印を出さず、「更新」は ↻ の印
// だけ、取り込み中は回る印だけにする。画面ごとの操作は、先頭に置くと1行に入りきらない幅では1行目に置き、期間の操作と「更新」を
// 2行目（固定バーは画面の下なので、下のメニューのすぐ上）にする（2026-12-03 利用者の決定。初めは Google/Bing を2行目にしていた。
// 境目の幅は page-bar.tsx の BarLeading）。それより広ければ左端に並べる

type Choice<T extends string> = { value: T; label: string };

// 固定バーの条件（期間・比べるなど）。ブラウザに保存し（lib/stored.ts。key は画面ごと、read は保存した値を条件の形にそろえる）、
// ‹ › で動かした位置（shift）だけは画面の中に持つ（開き直す・画面を移ると、いまの期間に戻る。2026-12-03 利用者の決定）。
// 保存した条件を読めるまで（ready が false の間）は、数字を取らない（lib/stored.ts）
export function usePeriodFilter<T extends { shift: number }>(
  key: string,
  read: (stored: Record<string, unknown>) => T,
  fallback: T,
): { filter: T; ready: boolean; change: (next: Partial<T>) => void } {
  const [stored, setStored] = useStored(key, read);
  const [shift, setShift] = useState(0);
  const filter = { ...(stored ?? fallback), shift };
  function change(next: Partial<T>) {
    if (next.shift !== undefined) setShift(next.shift);
    setStored({ ...filter, ...next, shift: 0 });
  }
  return { filter, ready: stored !== null, change };
}

export function PeriodBar<P extends string, C extends CompareName>({
  periods,
  period,
  onPeriod,
  range,
  canBack,
  canForward,
  onShift,
  compares,
  compare,
  onCompare,
  filters,
  leading,
  syncing,
  loading,
  onReload,
}: {
  periods: Choice<P>[];
  period: P;
  onPeriod: (period: P) => void;
  range: ReactNode; // ‹ › の間に出す、いまの期間（日付か、指定の期間の日付の入力）
  canBack: boolean;
  canForward: boolean; // いまの期間より先へは動かせない
  onShift: (step: -1 | 1) => void;
  compares: Choice<C>[];
  compare: C;
  onCompare: (compare: C) => void;
  filters?: ReactNode; // フィルターの中の、比べる期間の下に出す画面ごとの絞り込み
  leading?: ReactNode;
  syncing: boolean; // 画面を開いたときの取り込みが動いているか（デモでは出さない）。終わると、画面が数字を読み直す
  loading: boolean;
  onReload: () => void;
}) {
  usePullRefresh(onReload, loading); // スマホで中身を引っ張って離したときも「更新」と同じ
  return (
    <div className="flex flex-wrap items-center gap-x-1.5 gap-y-2 sm:gap-x-5">
      {leading && <BarLeading>{leading}</BarLeading>}
      <div className="flex items-center gap-x-1.5 max-sm:contents">
        <LabeledSelect
          label="期間"
          icon={<CalendarDays className="size-4 max-sm:hidden" aria-hidden />}
          value={period}
          options={periods}
          onChange={onPeriod}
        />
        <div className="flex items-center text-sm whitespace-nowrap text-ink">
          <Button variant="ghost" size="icon-sm" aria-label="期間を前へ" disabled={!canBack} onClick={() => onShift(-1)}>
            <ChevronLeft />
          </Button>
          {range}
          <Button variant="ghost" size="icon-sm" aria-label="期間を次へ" disabled={!canForward} onClick={() => onShift(1)}>
            <ChevronRight />
          </Button>
        </div>
        <Popover.Root>
          <Popover.Trigger render={<Button variant="outline" size="icon" aria-label="フィルター" />}>
            <Funnel />
          </Popover.Trigger>
          <Popover.Portal>
            {/* 固定バー（z-20）・ヘッダー（z-40）より上に出す */}
            <Popover.Positioner sideOffset={6} align="end" className="z-50">
              <Popover.Popup className="flex w-64 flex-col gap-3 rounded-lg bg-popover p-3 text-sm text-popover-foreground shadow-md ring-1 ring-foreground/10 outline-none">
                <FilterSelect label="比べる" value={compare} options={compares} onChange={onCompare} />
                {filters}
              </Popover.Popup>
            </Popover.Positioner>
          </Popover.Portal>
        </Popover.Root>
      </div>
      <div className="ml-auto flex items-center gap-3">
        {syncing && (
          <span className="flex items-center gap-1.5 whitespace-nowrap text-ink-3" role="status">
            <LoaderCircle className="size-3.5 animate-spin motion-reduce:animate-none" aria-hidden />
            <span className="max-sm:sr-only">取り込み中…</span>
          </span>
        )}
        <Button onClick={onReload} disabled={loading} className="max-sm:w-8 max-sm:px-0">
          <RefreshCw className={loading ? "animate-spin motion-reduce:animate-none sm:hidden" : "sm:hidden"} aria-hidden />
          <span className="max-sm:sr-only">{loading ? "取得中…" : "更新"}</span>
        </Button>
      </div>
    </div>
  );
}

// フィルターの中の、名前つきの選択（比べる期間と、GA4 の言語、SNS のすべて・X・Threads）。名前は左、選択は右に同じ幅でそろえる
export function FilterSelect<T extends string>(props: {
  label: string;
  value: T;
  options: Choice<T>[];
  onChange: (value: T) => void;
}) {
  return (
    <label className="flex items-center justify-between gap-3 text-ink-2 [&_select]:w-36">
      {props.label}
      <Select {...props} />
    </label>
  );
}
