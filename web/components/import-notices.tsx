import { Notice } from "@/components/notice";
import { EmptySites } from "@/components/site-selection";

// 本物で、出すサイトが無いとき・まだ取り込んでいないときのお知らせ（docs/01_design/screen_design.md §7・§9・§10）。
// SEO・アクセス・GA4 の画面で共通（デモは、いつも数字がある）
export function ImportNotices({
  source,
  empty,
  hasSites,
  imported,
  running,
  schedule,
}: {
  source: string; // 取り込み元の名前（Search Console・Cloudflare・GA4 など）
  empty: string; // サイトが無いときの案内（サイト設定へのリンクを添える）
  hasSites: boolean;
  imported: boolean; // 取り込んだ数字があるか
  running: boolean; // 取り込み中か
  schedule?: string; // 画面を開いたときに取り込む間隔（「1日1回」）。決まっていなければ省く
}) {
  if (!hasSites) return <EmptySites>{empty}</EmptySites>;
  if (imported) return null;
  return (
    <Notice kind="warning">
      {running
        ? `${source} の数字を取り込んでいます。終わると出ます。`
        : `まだ ${source} の数字がありません。ログイン中に画面を開くと${schedule ? `、${schedule}` : ""}取り込みます。`}
    </Notice>
  );
}
