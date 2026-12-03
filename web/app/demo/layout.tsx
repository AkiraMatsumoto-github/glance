import Link from "next/link";

import { DEMO_NAV, Header, MAIN } from "@/components/app-header";
import { buttonVariants } from "@/components/ui/button";

// デモの画面の共通部分（docs/01_design/screen_design.md §6）。ログインせずに、ダミーの数字で画面を見る。
// ヘッダーは「Glance」「デモ」の印、デモの画面のメニュー、「ログイン」だけ（ログアウトは出さない）。
// スマホはヘッダーを出さず（メニューだけ画面の下）、「ログイン」は設定の画面に置く（2026-12-03 利用者の決定）
export default function DemoLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <Header
        items={DEMO_NAV}
        brand={
          <>
            <Link href="/demo" className="text-lg font-semibold tracking-tight">
              Glance
            </Link>
            <span className="rounded-md bg-hover px-2 py-0.5 text-xs font-medium whitespace-nowrap text-ink-2">デモ</span>
          </>
        }
        end={
          <Link href="/login" className={buttonVariants({ size: "sm" })}>
            ログイン
          </Link>
        }
      />
      {/* 幅と余白は、各画面が固定バー（PageBar）と中身（PageBody）で持つ */}
      <main className={MAIN}>{children}</main>
    </>
  );
}
