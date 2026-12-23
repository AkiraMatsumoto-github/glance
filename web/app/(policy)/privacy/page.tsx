import type { Metadata } from "next";

import { ExternalLink, PolicyList, PolicySection } from "@/components/policy";

// プライバシーポリシー（docs/01_design/screen_design.md §8）。Google の同意画面の設定に、この URL を入れる。
// 取り込むもの・使い道・保存のしかたを変えたら、このページも直す
export const metadata: Metadata = { title: "プライバシーポリシー | Glance" };

export default function PrivacyPage() {
  return (
    <>
      <header className="flex flex-col gap-2">
        <h1 className="text-xl font-semibold">プライバシーポリシー</h1>
        <p className="text-ink-2">
          Glance（以下「本サービス」）は、松本 章（以下「運営者」）が提供する、{"Google アナリティクス 4"}・Google
          Search Console・Bing Webmaster Tools・Cloudflare・Buffer の数字を、複数のサイトをまとめて1つの画面で見るためのツールです。本サービスでの利用者の情報の扱いを、次のとおり定めます。
        </p>
      </header>

      <PolicySection title="1. 取得する情報">
        <PolicyList>
          <li>
            Google アカウントの情報：ログインに使う Google アカウントのメールアドレスと、アカウントを見分けるための
            ID。名前とプロフィール写真は保存しません。
          </li>
          <li>
            Google の API の許可：利用者が Google の同意画面で許可した、Google アナリティクスと Google Search Console
            の読み取りの許可（更新トークン）。
          </li>
          <li>
            Google アナリティクスと Google Search Console のデータ：利用者が設定で選んだプロパティ・サイトの、アクセス数・検索と Discover での表示回数とクリック数・検索語句・ページの
            URL・インデックスの状況など。読み取るだけで、書き換えはしません。
          </li>
          <li>Bing Webmaster Tools の情報：利用者が入力した API キーと、それで取得した検索とクロールのデータ。</li>
          <li>
            Cloudflare の情報：利用者が入力した API トークンと、それで取得した、サイトへのリクエストの集計（日時ごとの回数、ブラウザやボットの名乗り（User-Agent）、ページのパス、応答のステータス、Cloudflare
            がブロック・チャレンジしたか）。サイトを訪れた人の IP アドレスは取得しません。
          </li>
          <li>
            Buffer の情報：利用者が入力した API キーと、それで取得した、Buffer で送った X・Threads の投稿（本文・送った日時・投稿の
            URL）と、その表示・いいね・返信・リポストなどの数。読み取るだけで、投稿や書き換えはしません。
          </li>
          <li>利用者が入力した情報：サイトの名前など。</li>
          <li>クッキー：ログインの状態を保つためのクッキー。広告や行動の追跡のためのクッキーは使いません。</li>
        </PolicyList>
      </PolicySection>

      <PolicySection title="2. 使い道">
        <p>取得した情報は、次のことだけに使います。</p>
        <PolicyList>
          <li>利用者本人に、その利用者が許可したサイトの数字を画面で見せるため</li>
          <li>Google Search Console・Bing Webmaster Tools・Cloudflare・Buffer のデータを、利用者がログイン中に画面を開いたときに取り込んでおくため</li>
          <li>ログインした人が、使うことを許可された人かを確かめるため</li>
          <li>障害の調査と、不正な利用を防ぐため</li>
        </PolicyList>
        <p>広告、データの販売、ほかの利用者や第三者への提供、AI のモデルの学習には使いません。</p>
      </PolicySection>

      <PolicySection title="3. Google の API から受け取った情報の扱い">
        <p>
          本サービスが Google の API から受け取った情報の利用と、ほかのアプリへの転送は、Google API
          サービスのユーザーデータに関するポリシー（Limited Use の要件を含む）に従います。
        </p>
        <p lang="en" className="text-ink-2">
          Glance&apos;s use and transfer to any other app of information received from Google APIs will adhere to the
          Google API Services User Data Policy, including the Limited Use requirements.
        </p>
        <p>
          <ExternalLink href="https://developers.google.com/terms/api-services-user-data-policy" />
        </p>
      </PolicySection>

      <PolicySection title="4. 保管と安全">
        <PolicyList>
          <li>運営者が管理するサーバーに保存します。</li>
          <li>更新トークン・API キー・API トークンは、暗号化して保存します。</li>
          <li>データは利用者ごとに分けて保存し、ほかの利用者からは見えません。</li>
          <li>通信は https で暗号化します。通信の中継に、Cloudflare, Inc. のサービスを使います。</li>
        </PolicyList>
      </PolicySection>

      <PolicySection title="5. 第三者への提供">
        <p>法令に基づく場合を除き、利用者の同意なく、取得した情報を第三者に提供しません。</p>
      </PolicySection>

      <PolicySection title="6. 許可の取り消しと、データの削除">
        <PolicyList>
          <li>
            Google の許可は、Google アカウントの「サードパーティ製のアプリとサービス」の画面から、いつでも取り消せます。取り消すと、本サービスは
            Google のデータを取得できなくなります。
            <br />
            <ExternalLink href="https://myaccount.google.com/connections" />
          </li>
          <li>保存した情報とデータの削除を希望するときは、下の問い合わせ先に連絡してください。確かめたうえで削除します。</li>
        </PolicyList>
      </PolicySection>

      <PolicySection title="7. このポリシーの変更">
        <p>内容を変えるときは、このページに載せて知らせます。</p>
      </PolicySection>

      <PolicySection title="8. 問い合わせ先">
        <p>
          松本 章
          <br />
          メール：<a href="mailto:info@crosia.jp" className="underline underline-offset-4 hover:text-ink-2">info@crosia.jp</a>
        </p>
      </PolicySection>

      <p className="text-ink-3">
        制定日：2026年11月29日
        <br />
        改定日：2026年12月23日（Discover の情報を足した）
      </p>
    </>
  );
}
