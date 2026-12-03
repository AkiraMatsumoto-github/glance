import type { ReactNode } from "react";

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
