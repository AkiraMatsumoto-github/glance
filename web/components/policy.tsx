import Link from "next/link";

import { cn } from "@/lib/utils";

// プライバシーポリシー・利用規約のページの部品（docs/01_design/screen_design.md §8）

// 両方のページへのリンク。ログイン画面と、両方のページの下に出す
export function PolicyLinks({ className }: { className?: string }) {
  return (
    <nav aria-label="規約" className={cn("flex justify-center gap-4 text-xs text-ink-3", className)}>
      <Link href="/privacy" className="underline-offset-4 hover:text-ink hover:underline">
        プライバシーポリシー
      </Link>
      <Link href="/terms" className="underline-offset-4 hover:text-ink hover:underline">
        利用規約
      </Link>
    </nav>
  );
}

export function PolicySection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-base font-medium">{title}</h2>
      {children}
    </section>
  );
}

// 箇条書き。ページの中の箇条書きは、すべてこの形にそろえる
export function PolicyList({ children }: { children: React.ReactNode }) {
  return <ul className="list-disc space-y-1 pl-5">{children}</ul>;
}

// 外のページへのリンク。URL をそのまま見せる（どこへ行くか分かるように）
export function ExternalLink({ href }: { href: string }) {
  return (
    <a href={href} className="break-all underline underline-offset-4 hover:text-ink-2">
      {href}
    </a>
  );
}
