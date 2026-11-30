"use client";

import { cn } from "@/lib/utils";

// 切り替え（PV / UU、グラフ / 表）。枠の中に並べ、選んだほうを墨色の面に白い文字にする（design_guideline.md §6）。
// 今の条件で選べないもの（disabled）は薄くし、理由を title に書く
export function Segmented<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: { value: T; label: string; disabled?: boolean; title?: string }[];
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <div className="flex rounded-lg border p-0.5" role="group" aria-label={label}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={value === option.value}
          disabled={option.disabled}
          title={option.title}
          onClick={() => onChange(option.value)}
          className={cn(
            "rounded-md px-3 py-0.5 text-sm",
            value === option.value ? "bg-ink text-white" : "text-ink-2 hover:bg-hover",
            "disabled:cursor-not-allowed disabled:text-ink-3 disabled:hover:bg-transparent",
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
