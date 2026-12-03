"use client";

import { Bot, ChartColumn, Clock, type LucideIcon, Search, Settings } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

// ログイン後の画面のメニュー。デモは同じ並びで、道の頭に /demo を付ける（DEMO_NAV）。
// 設定は、横幅を取らないよう「サイト設定」を「設定」にした（2026-12-01 利用者の決定）。
// icon は、スマホの下のメニューに出す印（文字は出さず、読み上げだけ。2026-12-03 利用者の決定）
type NavItem = { href: string; label: string; icon: LucideIcon };

export const NAV: NavItem[] = [
  { href: "/", label: "リアルタイム", icon: Clock },
  { href: "/ga4", label: "GA4", icon: ChartColumn },
  { href: "/seo", label: "SEO", icon: Search },
  { href: "/access", label: "アクセス", icon: Bot },
  { href: "/settings/sites", label: "設定", icon: Settings },
];
export const DEMO_NAV = NAV.map((item) => ({ ...item, href: item.href === "/" ? "/demo" : `/demo${item.href}` }));

// 中身（main）の見た目。スマホは、固定バーを中身の下に回すため縦並びにし（page-bar.tsx）、画面の下に固定したメニュー
// （高さ h-14）に固定バーが隠れないよう、その分を空ける
export const MAIN = "flex-1 max-sm:flex max-sm:flex-col max-sm:pb-14";

// メニュー。いま開いている画面を灰色の面にする。
// PC はヘッダーの中に文字で並べ、入りきらないときはメニューの中だけ横にスクロールさせる（ページの幅は広げない）。
// スマホは画面の下に固定し、印だけを等しい幅で並べる（2026-12-03 利用者の決定。GA4 のアプリにならった）
function HeaderNav({ items }: { items: NavItem[] }) {
  const pathname = usePathname();
  return (
    <nav className="flex min-w-0 items-center gap-1 overflow-x-auto text-sm max-sm:fixed max-sm:inset-x-0 max-sm:bottom-0 max-sm:z-40 max-sm:h-14 max-sm:border-t max-sm:bg-surface max-sm:px-2">
      {items.map(({ href, label, icon: Icon }) => (
        <Link
          key={href}
          href={href}
          className={cn(
            "flex items-center justify-center rounded-md px-3 py-1.5 whitespace-nowrap text-ink-2 hover:bg-hover hover:text-ink max-sm:flex-1 max-sm:py-2",
            pathname === href && "bg-hover font-medium text-ink",
          )}
        >
          <Icon className="size-5 sm:hidden" aria-hidden />
          <span className="max-sm:sr-only">{label}</span>
        </Link>
      ))}
    </nav>
  );
}

// ヘッダー（本物とデモで共通）。PC は上に固定し、左に brand（「Glance」など）とメニュー、右端に end（デモの「ログイン」）。
// スクロールしても上に固定する。ダイアログ（z-50）より下、本文より上。
// スマホはヘッダーを出さず、メニューだけを画面の下に固定する（2026-12-03 利用者の決定。縦の幅を空けるため。デモの「ログイン」は
// 設定の画面に置く）
export function Header({ items, brand, end }: { items: NavItem[]; brand: ReactNode; end?: ReactNode }) {
  return (
    <header className="sticky top-0 z-40 border-b bg-surface max-sm:contents">
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-6 px-6 max-sm:contents">
        <div className="flex shrink-0 items-center gap-2 max-sm:hidden">{brand}</div>
        <HeaderNav items={items} />
        {end && <div className="ml-auto shrink-0 max-sm:hidden">{end}</div>}
      </div>
    </header>
  );
}

// ログイン後の画面のヘッダーは「Glance」とメニューだけ。ログイン中のアカウントと「ログアウト」は、設定の画面に置く
// （2026-12-01 利用者の決定）
export function AppHeader() {
  return (
    <Header
      items={NAV}
      brand={
        <Link href="/" className="text-lg font-semibold tracking-tight">
          Glance
        </Link>
      }
    />
  );
}
