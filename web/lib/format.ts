const numberFormat = new Intl.NumberFormat("ja-JP");

export function formatNumber(value: number): string {
  return numberFormat.format(value);
}

// 軸の目盛りと、カードの表示回数。1万を超えたら「1.2万」の形にする（docs/01_design/design_guideline.md §5）
export function formatCompact(value: number): string {
  if (Math.abs(value) >= 10000) {
    return `${Number((value / 10000).toFixed(1))}万`;
  }
  return numberFormat.format(value);
}

// 割合（0.026 → 2.6%）
export function formatPercent(ratio: number, digits = 1): string {
  return `${(ratio * 100).toFixed(digits)}%`;
}

// 時刻は日本時間で出す（docs/01_design/screen_design.md §1）
export function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString("ja-JP", {
    timeZone: "Asia/Tokyo",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

// 日付（2026-11-23）。API の日付は、その日そのもの（時刻もタイムゾーンもない）なので、Date にせず文字のまま分ける
function dateParts(isoDate: string): { year: number; month: number; day: number; weekday: string } {
  const [year, month, day] = isoDate.split("-").map(Number);
  const weekday = "日月火水木金土"[new Date(Date.UTC(year, month - 1, day)).getUTCDay()];
  return { year, month, day, weekday };
}

// 軸の目盛りと固定バーの期間（11/23）
export function formatShortDate(isoDate: string): string {
  const { month, day } = dateParts(isoDate);
  return `${month}/${day}`;
}

// 文の中の日付（11月23日）。年・曜日は、要るところだけ付ける
export function formatDate(isoDate: string, { year = false, weekday = false } = {}): string {
  const p = dateParts(isoDate);
  return `${year ? `${p.year}年` : ""}${p.month}月${p.day}日${weekday ? `（${p.weekday}）` : ""}`;
}

// 固定バーの期間（11/26〜12/2。1日だけなら 12/3（木））。年は、今年（日本時間）でない日にだけ付ける（2025/12/1〜12/31）
// （2026-12-03 利用者の決定。初めは「2026年11月26日〜12月2日（7日間）を ◯ と比べる」と、年・日数・比べる期間まで出していた）
export function formatPeriod(start: string, end: string): string {
  const thisYear = Number(jstDate(new Date().toISOString()).slice(0, 4));
  const startYear = dateParts(start).year;
  const short = (isoDate: string, year: boolean) => `${year ? `${dateParts(isoDate).year}/` : ""}${formatShortDate(isoDate)}`;
  const first = short(start, startYear !== thisYear);
  if (start === end) return `${first}（${dateParts(start).weekday}）`;
  return `${first}〜${short(end, dateParts(end).year !== startYear)}`;
}

function utcDay(isoDate: string): number {
  const { year, month, day } = dateParts(isoDate);
  return Date.UTC(year, month - 1, day);
}

const DAY_MS = 86_400_000;

// 期間の日数（両端を含む）
export function countDays(start: string, end: string): number {
  return (utcDay(end) - utcDay(start)) / DAY_MS + 1;
}

// days 日後の日付（前なら負の数）
export function addDays(isoDate: string, days: number): string {
  return new Date(utcDay(isoDate) + days * DAY_MS).toISOString().slice(0, 10);
}

// サイトの色。並び順に --series-1〜8 を割り当て、9サイト目からは灰色の「その他」（色は作らない。同 §2.2）
export const SERIES_COUNT = 8;

export function siteColor(index: number): string {
  return index < SERIES_COUNT ? `var(--series-${index + 1})` : "var(--series-other)";
}

// 合計の線。サイトの色を使わず墨色（同 §2.2）。TOTAL_KEY はグラフの行で合計を入れる名前
export const TOTAL_COLOR = "var(--ink)";
export const TOTAL_KEY = "total";

// 時刻つきの値（ISO 形式）を、日本時間の部品に分ける（アクセスの画面。screen_design.md §9）
const jstParts = new Intl.DateTimeFormat("ja-JP", {
  timeZone: "Asia/Tokyo",
  year: "numeric",
  month: "numeric",
  day: "numeric",
  hour: "numeric",
  weekday: "short",
  hourCycle: "h23",
});

function partsOf(iso: string): Record<string, string> {
  return Object.fromEntries(jstParts.formatToParts(new Date(iso)).map((p) => [p.type, p.value]));
}

// 時刻つきの値の、日本時間の日付（2026-11-23）
export function jstDate(iso: string): string {
  const p = partsOf(iso);
  return `${p.year}-${p.month.padStart(2, "0")}-${p.day.padStart(2, "0")}`;
}

// 符号付きの差（+12%・-0.5pt）。0 になる差は「±0」
export function formatSigned(value: number, digits: number, unit: string): string {
  const text = Math.abs(value).toFixed(digits);
  if (Number(text) === 0) return `±0${unit}`;
  return `${value > 0 ? "+" : "-"}${text}${unit}`;
}

// 軸の目盛り。時（14時）か、日付（11/29）
export function formatHourTick(iso: string): string {
  return `${partsOf(iso).hour}時`;
}

export function formatDayTick(iso: string): string {
  const p = partsOf(iso);
  return `${p.month}/${p.day}`;
}

// 1時間の区切り（11月29日（日）14時）と、1日の区切り（11月29日（日））
export function formatHourSlot(iso: string): string {
  const p = partsOf(iso);
  return `${p.month}月${p.day}日（${p.weekday}）${p.hour}時`;
}

export function formatDaySlot(iso: string): string {
  const p = partsOf(iso);
  return `${p.month}月${p.day}日（${p.weekday}）`;
}

// 分までの時刻（12月3日（水）9:02。SNS の投稿を送った時刻）
const minuteFormat = new Intl.DateTimeFormat("ja-JP", { timeZone: "Asia/Tokyo", hour: "numeric", minute: "2-digit", hourCycle: "h23" });

export function formatMinuteSlot(iso: string): string {
  return `${formatDaySlot(iso)}${minuteFormat.format(new Date(iso))}`;
}

// 表の送信日時（12/03 09:02。SNS の投稿の表。2026-12-09 利用者の指定で、月・日・時・分を2桁ずつ）
const shortMinuteFormat = new Intl.DateTimeFormat("ja-JP", {
  timeZone: "Asia/Tokyo",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

export function formatShortMinute(iso: string): string {
  const p = Object.fromEntries(shortMinuteFormat.formatToParts(new Date(iso)).map((part) => [part.type, part.value]));
  return `${p.month}/${p.day} ${p.hour}:${p.minute}`;
}

// 国の名前（JP → 日本）。国のコードでないもの（(not set) など）は「不明」
const regionNames = new Intl.DisplayNames(["ja"], { type: "region" });

export function countryName(code: string): string {
  if (!/^[A-Z]{2}$/.test(code)) return "不明";
  return regionNames.of(code) ?? code;
}

// 時間（65 → 1分05秒、42 → 42秒）
export function formatDuration(seconds: number): string {
  const s = Math.round(seconds);
  const m = Math.floor(s / 60);
  return m > 0 ? `${m}分${String(s % 60).padStart(2, "0")}秒` : `${s}秒`;
}
