import { LoaderCircle } from "lucide-react";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";

// 画面の組み立て（docs/01_design/screen_design.md §1）。ヘッダーの下に固定バー、その下に中身。

// 固定バー。画面全体に効く操作（期間・切り替え・更新・追加など）を置き、スクロールしても常に出す。
// 画面の端から端まで白い面と下の線で、ヘッダーの2段目のように見せる。
// ヘッダー（高さ 56px・z-40）のすぐ下に付け、z-20 でカードより上に出す
export function PageBar({ children }: { children: ReactNode }) {
  return (
    <div className="sticky top-14 z-20 border-b bg-surface">
      <div className="mx-auto max-w-6xl space-y-1.5 px-4 py-2.5 sm:px-6">{children}</div>
    </div>
  );
}

// 中身。幅と余白を画面の間でそろえる（design_guideline.md §4）
export function PageBody({ children }: { children: ReactNode }) {
  return <div className="mx-auto w-full max-w-6xl space-y-5 px-4 py-6 sm:px-6">{children}</div>;
}

// 固定バーの選択（期間・比べるなど）の見た目
export const CONTROL = "h-8 rounded-md border bg-surface px-2 text-sm text-ink";

// 名前つきの選択（固定バーの期間・比べる・言語と、表のサイト）。スマホでは1行に収めるため、名前は読み上げだけにする
export function LabeledSelect<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
}) {
  return (
    <label className="flex items-center gap-2 text-ink-2">
      <span className="max-sm:sr-only">{label}</span>
      {/* 読み上げの名前は label だけにする（label の中の文字だと、選択肢の文字まで名前に入る） */}
      <select aria-label={label} className={CONTROL} value={value} onChange={(e) => onChange(e.target.value as T)}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

// SEO・アクセスの固定バーの並べ方。PC は「左の操作｜右の更新」の下に実際の期間、スマホは操作で1行を使い、「更新」は2行目の右に回す
export const BAR_GRID =
  "grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1.5 [grid-template-areas:'controls_controls'_'range_refresh'] sm:[grid-template-areas:'controls_refresh'_'range_range']";

// 固定バーの右。取り込み中の印、いつの数字か（スマホでは出さず、期間の行に回す）、「更新」
export function RefreshArea({
  syncing,
  info,
  loading,
  onReload,
}: {
  syncing: boolean; // 画面を開いたときの取り込みが動いているか（デモでは出さない）。終わると、画面が数字を読み直す
  info: string | null; // 「11月26日までのデータ」「14:05:12 に取得」など
  loading: boolean;
  onReload: () => void;
}) {
  return (
    <div className="flex items-center gap-3 justify-self-end [grid-area:refresh]">
      {syncing && (
        <span className="flex items-center gap-1.5 whitespace-nowrap text-ink-3" role="status">
          <LoaderCircle className="size-3.5 animate-spin motion-reduce:animate-none" aria-hidden />
          取り込み中…
        </span>
      )}
      {info && <span className="text-ink-3 max-sm:hidden">{info}</span>}
      <Button onClick={onReload} disabled={loading}>
        {loading ? "取得中…" : "更新"}
      </Button>
    </div>
  );
}
