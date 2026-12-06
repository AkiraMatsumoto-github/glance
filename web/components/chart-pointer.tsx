"use client";

import { useCallback, useEffect, useLayoutEffect, useState } from "react";
import { useActiveTooltipCoordinate, useActiveTooltipDataPoints, useYAxisScale } from "recharts";

// 折れ線のホバーのカード・縦の線・大きい点を出す条件（2026-12-06 利用者の依頼。スマホで、線の無い所に触れただけでカードが
// 出て、指を離しても残っていた）。区切りごとの折れ線（date-line-chart.tsx）と、リアルタイムの分ごとの推移で共通。PC のマウスも同じ
// - 指・マウスが、その区切りのいちばん上の線（比べる期間の破線も含む）より下にあるときだけ出す。線ちょうどを触っても出るよう、
//   線の少し上（LINE_REACH_PX）までは出す
// - 画面（ダイアログの中身も）をスクロールしたら消す。次にグラフに触れる・マウスを動かすと、また出す
// キーボード（グラフを選んで ← →）で動かしたときは、recharts が縦の位置をグラフの真ん中にするので、真ん中に線が届かない区切りでは出ない

const LINE_REACH_PX = 16; // 線より上で、まだ出す幅（指の太さぶん）

// グラフ（LineChart）ごとに1つ使う。visible が、カード・縦の線・大きい点を出してよいか。
// resume は LineChart の onMouseMove・onTouchStart に渡し、setOnLines は PointerWatch の onChange に渡す
export function useChartPointer() {
  const [onLines, setOnLines] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const hide = () => setScrolled(true);
    // スクロールの通知は親に伝わらないので、document で先に受ける（画面・ダイアログの中身・表の横のスクロールのどれでも消す）
    document.addEventListener("scroll", hide, { capture: true, passive: true });
    return () => document.removeEventListener("scroll", hide, { capture: true });
  }, []);
  const resume = useCallback(() => setScrolled(false), []);
  return { visible: onLines && !scrolled, setOnLines, resume };
}

// LineChart の中に置く。指・マウスが、いちばん上の線より下（と線の少し上）にあるかを onChange で伝える。keys は描いている線の列
export function PointerWatch({ keys, onChange }: { keys: string[]; onChange: (onLines: boolean) => void }) {
  const pointer = useActiveTooltipCoordinate(); // 横はその区切りの位置、縦は指・マウスの位置
  const row = useActiveTooltipDataPoints<Record<string, unknown>>()?.[0];
  const scale = useYAxisScale();
  const values = row ? keys.map((key) => row[key]).filter((v): v is number => typeof v === "number") : [];
  const top = values.length > 0 && scale ? scale(Math.max(...values)) : undefined; // いちばん上の線の高さ（画面の位置）
  const onLines = pointer !== undefined && top !== undefined && pointer.y >= top - LINE_REACH_PX;
  // 描く前に伝える（線の上でカードが一瞬出てから消えるのを防ぐ）
  useLayoutEffect(() => onChange(onLines), [onLines, onChange]);
  return null;
}
