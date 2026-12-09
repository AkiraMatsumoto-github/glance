import type { ReactNode } from "react";

// 画面の組み立て（docs/01_design/screen_design.md §1）。PC はヘッダーの下に固定バー、その下に中身。
// スマホは、中身の下に固定バー、その下（画面のいちばん下）にメニュー（2026-12-03 利用者の決定。GA4 のアプリにならった）。
// どちらも、画面の枠（app-header.tsx の AppShell）の main の直下に、固定バー・中身の順に置く

// 固定バー。画面全体に効く操作（期間・切り替え・更新・追加など）を置き、スクロールしても常に出す。z-20 でカードより上に出す。
// 面は少し透かし、後ろの中身をぼかして見せる（2026-12-03 利用者の決定。ぼかせないブラウザでは透かさない）。
// PC は、ヘッダー（高さ 56px・z-40）のすぐ下に付け、画面の端から端まで白い面と下の線で、ヘッダーの2段目のように見せる。
// スマホは、並びの最後に回し（main は縦並びで、中身だけをスクロールする）、main の下の端（メニューのすぐ上）に付け、上の線で区切る
export function PageBar({ children }: { children: ReactNode }) {
  return (
    <div className="sticky z-20 bg-surface supports-backdrop-filter:bg-surface/50 supports-backdrop-filter:backdrop-blur-md max-sm:order-last max-sm:bottom-0 max-sm:border-t sm:top-14 sm:border-b">
      <div className="mx-auto max-w-6xl space-y-1.5 px-4 py-2.5 sm:px-6">{children}</div>
    </div>
  );
}

// 中身。幅と余白を画面の間でそろえる（design_guideline.md §4）。スマホは、中身が短くても固定バーが画面の下に来るよう伸ばす
export function PageBody({ children }: { children: ReactNode }) {
  return <div className="mx-auto w-full max-w-6xl space-y-5 px-4 py-6 max-sm:flex-1 sm:px-6">{children}</div>;
}

// 固定バーの左端に置く、画面ごとの操作（SEO の［Google｜Bing］、GA4 の［リアルタイム｜レポート］）。先頭に置くと1行に
// 入りきらない幅（560px 未満）では、行の幅いっぱいを取らせて1行目に置き、ほかの操作を2行目にする（2026-12-03 利用者の決定。
// period-bar.tsx）。それより広ければ左端に並べる。
// 境目は、いちばん幅の要る GA4 のレポートに合わせる（期間の操作と「更新」と並べて1行に要るのは、7日間で約530px。日付の長い
// 期間はもう少し要る）。初めは Google/Bing に合わせて 512px（1行に要るのは約490px）にしていて、［リアルタイム｜レポート］を
// 足すと 512〜550px ほどで「更新」だけが2行目に落ちた（2026-12-09）
export function BarLeading({ children }: { children: ReactNode }) {
  return <div className="flex max-[35rem]:basis-full">{children}</div>;
}

// 固定バー・フィルターの選択と日付の入力の見た目
export const CONTROL = "h-8 rounded-md border bg-surface px-2 text-sm text-ink";

type SelectProps<T extends string> = {
  label: string; // 読み上げの名前
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
};

// 選択（固定バー・フィルター・表で共通の見た目）。読み上げの名前は label だけにする（囲む label の文字だと、選択肢の文字まで
// 名前に入る）
export function Select<T extends string>({ label, value, options, onChange }: SelectProps<T>) {
  return (
    <select aria-label={label} className={CONTROL} value={value} onChange={(e) => onChange(e.target.value as T)}>
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

// 名前つきの選択（固定バーの期間と、表のサイト）。スマホでは1行に収めるため、名前は読み上げだけにする。
// icon を渡すと、名前の代わりに印を出す（固定バーの期間のカレンダー。名前は読み上げだけ）
export function LabeledSelect<T extends string>({ icon, ...props }: SelectProps<T> & { icon?: ReactNode }) {
  return (
    <label className={icon ? "flex items-center gap-1.5 text-ink-2" : "flex items-center gap-2 text-ink-2"}>
      {icon ?? <span className="max-sm:sr-only">{props.label}</span>}
      <Select {...props} />
    </label>
  );
}
