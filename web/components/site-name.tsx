import { cn } from "@/lib/utils";

// サイトの色の丸と名前（docs/01_design/design_guideline.md §2.2）。表のサイトの列・列の見出し、グラフのホバーのカードで共通に使う。
// 長い名前は省略する。className は名前の文字に付ける（ホバーのカードでは薄い墨色、合計は太字など）
export function SiteName({ name, color, className }: { name: string; color: string | undefined; className?: string }) {
  return (
    <span className="flex min-w-0 items-center gap-2">
      <span className="size-2 shrink-0 rounded-full" style={{ backgroundColor: color }} aria-hidden />
      <span className={cn("truncate", className)}>{name}</span>
    </span>
  );
}
