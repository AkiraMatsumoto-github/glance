"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { NAV } from "@/components/app-header";
import { Notice } from "@/components/notice";
import { PolicyLinks } from "@/components/policy";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

// ログイン画面（docs/01_design/screen_design.md §2）
const MESSAGES: Record<string, string> = {
  not_allowed: "このアカウントは使えません。別の Google アカウントでログインしてください。",
  cancelled: "ログインを中止しました。",
  reauth: "Google の許可が切れました。ログインし直してください。",
  failed: "ログインできませんでした。時間をおいてもう一度試してください。",
};

// ログインは FastAPI が受ける（Google の同意画面へ送る）。許可が切れたときは、同意画面を必ず出して
// 更新トークンをもらい直す（2回目以降の同意では、Google は更新トークンを返さないため）
function LoginForm() {
  const error = useSearchParams().get("error");
  const href = error === "reauth" ? "/api/auth/login?prompt=consent" : "/api/auth/login";
  return (
    <>
      <a href={href} className={buttonVariants({ size: "lg", className: "w-full" })}>
        Google でログイン
      </a>
      {error && <Notice className="w-full text-left">{MESSAGES[error] ?? MESSAGES.failed}</Notice>}
    </>
  );
}

// Google の同意画面の設定では、この画面をアプリのホームページにする（docs/01_design/screen_design.md §2）
export default function LoginPage() {
  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-6 px-4 py-16">
      <Card className="w-full max-w-sm">
        <CardContent className="flex flex-col items-center gap-6 py-6 text-center">
          <div className="flex flex-col gap-2">
            <h1 className="text-2xl font-semibold tracking-tight">Glance</h1>
            <p className="text-ink-2">GA4・Search Console・Bing の数字を、サイトをまたいで1つの画面で見られます。</p>
          </div>
          <Suspense>
            <LoginForm />
          </Suspense>
          {/* ログインしない人も、ダミーの数字で画面を試せる（docs/01_design/screen_design.md §2・§6）。見られる画面の名前は、
              メニューの名前から作る（書き写すと、メニューに足した画面が抜ける） */}
          <div className="w-full border-t pt-5">
            <Link href="/demo" className={buttonVariants({ variant: "outline", size: "lg", className: "w-full" })}>
              ログインせずにデモを見る
            </Link>
            <p className="mt-2 text-xs text-ink-3">
              ダミーの数字で、{NAV.map((item) => item.label).join("・")}の画面を見られます。
            </p>
          </div>
        </CardContent>
      </Card>
      <PolicyLinks />
    </main>
  );
}
