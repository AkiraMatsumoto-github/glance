"use client";

import { RefreshCw } from "lucide-react";
import { createContext, type ReactNode, type RefObject, useContext, useEffect, useRef, useState } from "react";

import { cn } from "@/lib/utils";

// 引っ張って更新（docs/01_design/screen_design.md §1。2026-12-10 利用者の依頼）。スマホで、中身をいちばん上から下に引っ張って
// 離すと、その画面の「更新」と同じことをする。スマホは中身だけをスクロールする作り（app-header.tsx の AppShell）で、ブラウザの
// 「引っ張って再読み込み」が効かないため、ここで作る。PC（中身がスクロールしない）では動かない。
// 「更新」のある画面だけ（固定バーの「更新」が usePullRefresh で渡す）。離したら印は戻し、取っている間は、固定バーの「更新」の
// 回る印と中身の印で示す

const PULL_TRIGGER = 64; // これだけ引っ張って離すと更新する（px）
const PULL_MAX = 96; // 引っ張れる長さの上限（px）
const PULL_RATE = 0.5; // 指の動きに対する、中身の動き

type Refresh = { run: () => void; disabled: boolean };
type Slot = RefObject<Refresh | null>;

const RefreshSlot = createContext<Slot | null>(null);

// 固定バーの「更新」と同じことを、引っ張って離したときにもする。disabled の間（取っている間）は引っ張れない
export function usePullRefresh(run: () => void, disabled: boolean) {
  const slotRef = useContext(RefreshSlot);
  useEffect(() => {
    if (!slotRef) return;
    slotRef.current = { run, disabled };
    return () => {
      slotRef.current = null;
    };
  }, [slotRef, run, disabled]);
}

// scroller は中身のスクロールの枠（AppShell の main）。その中の先頭に、引っ張った長さだけ印を出し、中身を下げる
export function PullRefresh({ scroller, children }: { scroller: RefObject<HTMLElement | null>; children: ReactNode }) {
  const slotRef = useRef<Refresh | null>(null);
  const [pull, setPull] = useState(0);

  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    let startY: number | null = null; // 引っ張り始めた指の位置。引っ張れないときは null
    let distance = 0;
    function start(e: TouchEvent) {
      const canPull = el!.scrollTop <= 0 && getComputedStyle(el!).overflowY !== "visible" && slotRef.current && !slotRef.current.disabled;
      startY = canPull ? e.touches[0].clientY : null;
      distance = 0;
    }
    function move(e: TouchEvent) {
      if (startY === null) return;
      if (el!.scrollTop > 0) {
        // 上へスクロールしてから戻したときなど。引っ張りはやめる
        startY = null;
        distance = 0;
      } else {
        distance = Math.min(Math.max(0, (e.touches[0].clientY - startY) * PULL_RATE), PULL_MAX);
      }
      setPull(distance);
    }
    function end() {
      if (startY !== null && distance >= PULL_TRIGGER) slotRef.current?.run();
      cancel();
    }
    function cancel() {
      startY = null;
      distance = 0;
      setPull(0);
    }
    el.addEventListener("touchstart", start, { passive: true });
    el.addEventListener("touchmove", move, { passive: true });
    el.addEventListener("touchend", end);
    el.addEventListener("touchcancel", cancel);
    return () => {
      el.removeEventListener("touchstart", start);
      el.removeEventListener("touchmove", move);
      el.removeEventListener("touchend", end);
      el.removeEventListener("touchcancel", cancel);
    };
  }, [scroller]);

  const ready = pull >= PULL_TRIGGER;
  return (
    <RefreshSlot value={slotRef}>
      {/* 引っ張った長さの分だけ印を出す。離すと更新するところまで引っ張ると、印を濃くする。戻るときだけ動きを付ける */}
      <div
        aria-hidden
        className={cn(
          "flex shrink-0 items-end justify-center overflow-hidden sm:hidden",
          pull === 0 && "transition-[height] motion-reduce:transition-none",
        )}
        style={{ height: pull }}
      >
        <RefreshCw
          className={cn("mb-3 size-5", ready ? "text-ink" : "text-ink-3")}
          style={{ transform: `rotate(${(pull / PULL_TRIGGER) * 180}deg)` }}
        />
      </div>
      {children}
    </RefreshSlot>
  );
}
