"use client";

import { formatNumber } from "@/lib/format";

// 区切りごとの回数の小さな棒（アクセスの UA・ページの中身、SNS の投稿の中身）。区切りごとに薄い枠を敷き、0 の区切りも
// 空いた枠として見せる（棒を詰めない。2026-11-29 利用者の指摘）。値は読み上げ用に、いちばん多い区切りを文で添える
export function CountBars({
  points,
  slot,
  unit,
  none,
}: {
  points: { time: string; count: number }[];
  slot: (time: string) => string; // 区切りの書き方（「11月29日（土）14時」など）
  unit: string; // 数の単位（「回」「セッション」）
  none: string; // 区切りが無いときの読み上げ
}) {
  const max = Math.max(1, ...points.map((p) => p.count));
  const peak = points.reduce<(typeof points)[number] | null>((a, b) => (a === null || b.count > a.count ? b : a), null);
  const label = peak ? `いちばん多いのは ${slot(peak.time)} の ${formatNumber(peak.count)} ${unit}` : none;
  return (
    <div>
      <div className="flex h-16 gap-1" role="img" aria-label={label}>
        {points.map((p) => (
          <div
            key={p.time}
            className="flex min-w-0 flex-1 items-end rounded-t-sm bg-hover"
            title={`${slot(p.time)}　${formatNumber(p.count)} ${unit}`}
          >
            <div className="w-full rounded-t-sm bg-ink-3" style={{ height: `${Math.max(p.count ? 4 : 0, (p.count / max) * 100)}%` }} />
          </div>
        ))}
      </div>
      {points.length > 0 && (
        <div className="mt-1 flex justify-between text-xs text-ink-3">
          <span>{slot(points[0].time)}</span>
          <span>{slot(points[points.length - 1].time)}</span>
        </div>
      )}
    </div>
  );
}
