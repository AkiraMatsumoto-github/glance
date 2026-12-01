"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/utils";

// ログイン後の画面のメニュー。デモは同じ並びで、道の頭に /demo を付ける（DEMO_NAV）。
// 設定は、横幅を取らないよう「サイト設定」を「設定」にした（2026-12-01 利用者の決定）
export const NAV = [
  { href: "/", label: "リアルタイム" },
  { href: "/ga4", label: "GA4" },
  { href: "/seo", label: "SEO" },
  { href: "/access", label: "アクセス" },
  { href: "/settings/sites", label: "設定" },
];
export const DEMO_NAV = NAV.map((item) => ({ ...item, href: item.href === "/" ? "/demo" : `/demo${item.href}` }));

// ヘッダーのメニュー。いま開いている画面を灰色の面にする。デモのヘッダーでも使う
export function HeaderNav({ items }: { items: { href: string; label: string }[] }) {
  const pathname = usePathname();
  return (
    // 入りきらない狭い画面では、メニューの中だけ横にスクロールさせる（ページの幅は広げない）
    <nav className="flex min-w-0 items-center gap-1 overflow-x-auto text-sm">
      {items.map((item) => (
        <Link
          key={item.href}
          href={item.href}
          className={cn(
            "rounded-md px-1.5 py-1.5 whitespace-nowrap text-ink-2 hover:bg-hover hover:text-ink sm:px-3",
            pathname === item.href && "bg-hover font-medium text-ink",
          )}
        >
          {item.label}
        </Link>
      ))}
    </nav>
  );
}

// ヘッダーは「Glance」とメニューだけ。ログイン中のアカウントと「ログアウト」は、設定の画面に置く（2026-12-01 利用者の決定）
export function AppHeader() {
  return (
    // スクロールしても上に固定する。ダイアログ（z-50）より下、本文より上
    <header className="sticky top-0 z-40 border-b bg-surface">
      {/* スマホでは横幅が足りないので、間を詰め、「Glance」の字を出さない（デモのヘッダーと同じ） */}
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-2 px-4 sm:gap-6 sm:px-6">
        <Link href="/" className="text-lg font-semibold tracking-tight max-sm:hidden">
          Glance
        </Link>
        <HeaderNav items={NAV} />
      </div>
    </header>
  );
}
