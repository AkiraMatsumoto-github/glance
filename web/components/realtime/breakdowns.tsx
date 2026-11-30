import { DEVICES, ShareBars, deviceOf, topCategories } from "@/components/share-bars";
import { countryName } from "@/lib/format";
import type { BreakdownRow, OkSite } from "@/lib/types";

// デバイス・国の内訳（docs/01_design/screen_design.md §3）。どちらもユーザーの属性なので、直近30分の UU の割合
// （同じ人が複数の区分から見ると、それぞれに数える）

const UNIT = "UU";
const EMPTY = "直近30分に来た人はいません";

function users(rows: BreakdownRow[]) {
  return rows.map((r) => ({ key: r.key, value: r.active_users }));
}

export function DeviceBars({ sites, colors }: { sites: OkSite[]; colors: Map<number, string> }) {
  return (
    <ShareBars
      title="デバイス（UU の割合）"
      unit={UNIT}
      empty={EMPTY}
      sites={sites}
      colors={colors}
      categories={DEVICES}
      categoryOf={deviceOf}
      rowsOf={(site) => users(site.devices)}
    />
  );
}

const TOP_COUNTRIES = 3;

// 選んだサイトを合わせて UU の多い3か国を出し、残りは「その他」
export function CountryBars({ sites, colors }: { sites: OkSite[]; colors: Map<number, string> }) {
  const rowsOf = (site: OkSite) => users(site.countries);
  const { categories, categoryOf } = topCategories(sites, rowsOf, TOP_COUNTRIES, countryName);
  return (
    <ShareBars
      title="国（UU の割合）"
      note="Zaraz で GA4 を入れているサイトでは、日本の読者の一部がアメリカ合衆国などと判定されます（調べたサイトでは、日本語の読者の PV の22%）。アメリカ合衆国の割合は、実際より多く出ます。"
      unit={UNIT}
      empty={EMPTY}
      sites={sites}
      colors={colors}
      categories={categories}
      categoryOf={categoryOf}
      rowsOf={rowsOf}
    />
  );
}
