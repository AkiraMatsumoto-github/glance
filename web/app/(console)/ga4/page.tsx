import Link from "next/link";

import { Notice } from "@/components/notice";
import { PageBody } from "@/components/page-bar";

// GA4（docs/01_design/screen_design.md §10）。GA4 の数字の取り込みはまだ無く、画面はデモ（/demo/ga4）で確かめる
// （2026-11-30 利用者の決定。画面の見た目を先に決め、取り込みはその後に作る）。取り込みを作ったら Ga4View を出す
export default function Ga4Page() {
  return (
    <PageBody>
      <h1 className="sr-only">GA4</h1>
      <Notice kind="warning">
        GA4 の数字の取り込みは、まだ作っていません。画面は
        <Link href="/demo/ga4" className="mx-1 font-medium underline underline-offset-4">
          デモ
        </Link>
        で見られます。
      </Notice>
    </PageBody>
  );
}
