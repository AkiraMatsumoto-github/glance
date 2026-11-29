import type { Metadata } from "next";

import { PolicyList, PolicySection } from "@/components/policy";

// 利用規約（docs/01_design/screen_design.md §8）。Google の同意画面の設定に、この URL を入れる
export const metadata: Metadata = { title: "利用規約 | Glance" };

export default function TermsPage() {
  return (
    <>
      <header className="flex flex-col gap-2">
        <h1 className="text-xl font-semibold">利用規約</h1>
        <p className="text-ink-2">
          この規約は、松本 章（以下「運営者」）が提供する Glance（以下「本サービス」）を使うときの条件を定めます。本サービスを使った人は、この規約に同意したものとします。
        </p>
      </header>

      <PolicySection title="1. 使える人">
        <p>
          本サービスにログインできるのは、運営者が許可したメールアドレスの Google
          アカウントだけです。ログインせずに見られるデモ（ダミーの数字）は、だれでも使えます。
        </p>
      </PolicySection>

      <PolicySection title="2. 利用者が守ること">
        <PolicyList>
          <li>
            Google アナリティクス・Google Search Console・Bing Webmaster Tools の、自分が見る権限を持つデータだけを使うこと
          </li>
          <li>それぞれのサービスの規約を守ること</li>
          <li>入力した API キーなどを、自分の責任で管理すること</li>
        </PolicyList>
      </PolicySection>

      <PolicySection title="3. 禁止事項">
        <PolicyList>
          <li>法令や公序良俗に反すること</li>
          <li>本サービスや、ほかの利用者のデータに、不正にアクセスすること</li>
          <li>サーバーに過度な負荷をかけること、本サービスの運営を妨げること</li>
          <li>ほかの人になりすますこと</li>
        </PolicyList>
      </PolicySection>

      <PolicySection title="4. 提供の変更と停止">
        <p>運営者は、予告なく、本サービスの内容を変えたり、提供を止めたりできます。</p>
      </PolicySection>

      <PolicySection title="5. 保証しないこと">
        <p>
          本サービスの数字は、それぞれのサービスの API から取得したものです。運営者は、数字の正確さ・完全さと、本サービスがいつでも使えることを保証しません。
        </p>
      </PolicySection>

      <PolicySection title="6. 責任の範囲">
        <p>
          運営者は、本サービスを使ったこと、または使えなかったことで利用者に生じた損害について、運営者に故意または重大な過失がある場合を除き、責任を負いません。
        </p>
      </PolicySection>

      <PolicySection title="7. 利用の停止">
        <p>利用者がこの規約に反したときは、運営者は予告なく、その利用者の利用を止められます。</p>
      </PolicySection>

      <PolicySection title="8. 規約の変更">
        <p>運営者は、この規約を変えられます。変えた規約は、このページに載せた時から効力を持ちます。</p>
      </PolicySection>

      <PolicySection title="9. 準拠法と裁判所">
        <p>
          この規約は日本の法律に従います。本サービスについての争いは、運営者の住所地を管轄する地方裁判所を、第一審の専属的合意管轄裁判所とします。
        </p>
      </PolicySection>

      <PolicySection title="10. 問い合わせ先">
        <p>
          松本 章
          <br />
          メール：<a href="mailto:info@crosia.jp" className="underline underline-offset-4 hover:text-ink-2">info@crosia.jp</a>
        </p>
      </PolicySection>

      <p className="text-ink-3">制定日：2026年11月29日</p>
    </>
  );
}
