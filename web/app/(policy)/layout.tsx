import Link from "next/link";

import { PolicyLinks } from "@/components/policy";

// プライバシーポリシー・利用規約の共通部分（docs/01_design/screen_design.md §8）。ログインしなくても見られる。
// Google の同意画面の設定（ブランディング）に、この2つの URL を入れる
export default function PolicyLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <header className="border-b bg-surface">
        <div className="mx-auto flex h-14 max-w-2xl items-center px-4 sm:px-6">
          <Link href="/login" className="text-lg font-semibold tracking-tight">
            Glance
          </Link>
        </div>
      </header>
      <main className="flex-1 bg-surface">
        <article className="mx-auto flex max-w-2xl flex-col gap-8 px-4 py-10 sm:px-6">{children}</article>
      </main>
      <footer className="border-t bg-surface py-6">
        <PolicyLinks />
      </footer>
    </>
  );
}
