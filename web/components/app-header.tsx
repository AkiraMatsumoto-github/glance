"use client";

import { Bot, ChartColumn, Clock, type LucideIcon, MessageCircle, Search, Settings } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, useEffect, useRef } from "react";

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
  { href: "/sns", label: "SNS", icon: MessageCircle },
  { href: "/settings/sites", label: "設定", icon: Settings },
];
export const DEMO_NAV = NAV.map((item) => ({ ...item, href: item.href === "/" ? "/demo" : `/demo${item.href}` }));

// メニュー。いま開いている画面を灰色の面にする。
// PC はヘッダーの中に文字で並べ、入りきらないときはメニューの中だけ横にスクロールさせる（ページの幅は広げない）。
// スマホは枠（AppShell）のいちばん下に置き、印だけを等しい幅で並べる（2026-12-03 利用者の決定。GA4 のアプリにならった）
function HeaderNav({ items }: { items: NavItem[] }) {
  const pathname = usePathname();
  return (
    <nav className="flex min-w-0 items-center gap-1 overflow-x-auto text-sm max-sm:order-last max-sm:h-14 max-sm:shrink-0 max-sm:border-t max-sm:bg-surface max-sm:px-2">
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

// 画面の枠（ログイン後とデモで共通）。ヘッダーと中身（main）。
// PC は、ヘッダーを上に固定し（左に brand（「Glance」など）とメニュー、右端に end（デモの「ログイン」））、ページ全体を
// スクロールする。ヘッダーはダイアログ（z-50）より下、本文より上。
// スマホは、ヘッダーを出さず（デモの「ログイン」は設定の画面に置く）、枠を画面の高さに合わせ、中身だけをスクロールさせる。
// 中身の下に固定バー（page-bar.tsx）、いちばん下にメニュー（2026-12-03 利用者の決定。縦の幅を空け、親指で届くように）。
// メニューを画面に固定（position: fixed）すると、ページのスクロールで Safari の下のツールバーが縮むたびに位置がずれ、開いた
// 直後は押しても反応しないことがあったため、ページ自体はスクロールさせない（ツールバーが縮まない）
export function AppShell({
  items,
  brand,
  end,
  children,
}: {
  items: NavItem[];
  brand: ReactNode;
  end?: ReactNode;
  children: ReactNode;
}) {
  // スマホは中身だけをスクロールするので、画面を移ったら中身をいちばん上に戻す（ページ全体のスクロールと違い、Next.js は
  // 戻さない）。PC は中身がスクロールしないので、何も起きない
  const pathname = usePathname();
  const main = useRef<HTMLElement>(null);
  useEffect(() => {
    main.current?.scrollTo({ top: 0 });
  }, [pathname]);

  return (
    <div className="flex flex-1 flex-col max-sm:h-dvh max-sm:flex-none max-sm:overflow-hidden">
      <header className="sticky top-0 z-40 border-b bg-surface max-sm:contents">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-6 px-6 max-sm:contents">
          <div className="flex shrink-0 items-center gap-2 max-sm:hidden">{brand}</div>
          <HeaderNav items={items} />
          {end && <div className="ml-auto shrink-0 max-sm:hidden">{end}</div>}
        </div>
      </header>
      {/* 幅と余白は、各画面が固定バー（PageBar）と中身（PageBody）で持つ。スマホは縦並びで、固定バーを中身の下に回す */}
      <main ref={main} className="flex-1 max-sm:flex max-sm:min-h-0 max-sm:flex-col max-sm:overflow-y-auto max-sm:overscroll-contain">
        {children}
      </main>
    </div>
  );
}
