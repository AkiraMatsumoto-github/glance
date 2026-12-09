"use client";

import { type ReactNode, useState } from "react";

import { Notice } from "@/components/notice";
import { LOCKED, Locked } from "@/components/sites/locked";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { api, errorMessage } from "@/lib/api";
import type { GscChoice, LinkTarget, SavedKey, Site } from "@/lib/types";
import { useData, useSave } from "@/lib/use-data";

// サイト設定の、Search Console・Bing・Cloudflare・Buffer の紐づけのダイアログ（docs/01_design/screen_design.md §4）。
// 本物は /api、デモは /api/demo から一覧を取る。デモは見るだけで、保存などのボタンは押せない

const NONE = ""; // 「紐づけない」

type DialogProps = {
  site: Site | null; // 開いているサイト。null なら閉じている
  base: string; // /api か /api/demo
  demo: boolean;
  onClose: () => void;
  onSaved: () => void; // 保存したら一覧を読み直す
};

// 紐づけ先（サイト・ドメイン・組織）の一覧から1つ選ぶ。最後に「紐づけない」
function SiteChoices({
  name,
  options,
  value,
  onChange,
  demo,
  badge,
  legend = "サイト",
}: {
  name: string;
  options: LinkTarget[];
  value: string;
  onChange: (value: string) => void;
  demo: boolean;
  badge?: (option: string) => ReactNode;
  legend?: string;
}) {
  return (
    <fieldset disabled={demo} title={demo ? LOCKED : undefined}>
      <legend className="mb-1.5 text-xs font-medium text-ink-3">{legend}</legend>
      {options.length === 0 && <p className="mb-2 text-ink-3">見られる{legend}がありません。</p>}
      <ul className="max-h-60 divide-y overflow-y-auto rounded-lg border">
        {[...options, { value: NONE, label: "" }].map((option) => (
          <li key={option.value || "none"}>
            <label className="flex cursor-pointer items-center gap-2.5 px-3 py-2 text-sm in-disabled:cursor-default">
              <input
                type="radio"
                name={name}
                value={option.value}
                checked={value === option.value}
                onChange={() => onChange(option.value)}
                className="accent-ink"
              />
              {option.value ? <span className="truncate">{option.label}</span> : <span className="text-ink-3">紐づけない</span>}
              {option.value && badge?.(option.value)}
            </label>
          </li>
        ))}
      </ul>
    </fieldset>
  );
}

function LinkDialog({
  open,
  onClose,
  title,
  description,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        {children}
      </DialogContent>
    </Dialog>
  );
}

// disabled は、まだ保存できないとき（Bing でキーを保存していないなど）。busy は送っている間だけ
function Footer({
  demo,
  busy,
  disabled = false,
  onCancel,
  onSave,
}: {
  demo: boolean;
  busy: boolean;
  disabled?: boolean;
  onCancel: () => void;
  onSave: () => void;
}) {
  return (
    <DialogFooter>
      <Button variant="outline" onClick={onCancel}>
        やめる
      </Button>
      <Locked demo={demo}>
        <Button disabled={demo || busy || disabled} onClick={onSave}>
          {busy ? "保存中…" : "保存"}
        </Button>
      </Locked>
    </DialogFooter>
  );
}

// --- Search Console -------------------------------------------------------------------------

// ログインしたアカウントが見られるサイトから選ぶ。連携なしなら、同じドメインのサイトを初めから選んでおく
export function GscDialog({ site, base, demo, onClose, onSaved }: DialogProps) {
  return (
    <LinkDialog
      open={site !== null}
      onClose={onClose}
      title="Search Console のサイトを選ぶ"
      description={`「${site?.name ?? ""}」に紐づける Search Console のサイトを、ログインしたアカウントが見られるサイトから選びます。`}
    >
      {site && <GscBody key={site.id} site={site} base={base} demo={demo} onClose={onClose} onSaved={onSaved} />}
    </LinkDialog>
  );
}

function GscBody({ site, base, demo, onClose, onSaved }: DialogProps & { site: Site }) {
  const loaded = useData<GscChoice>(`${base}/sites/${site.id}/gsc`);
  const [picked, setPicked] = useState<string | null>(null);
  const { busy, error, save } = useSave(() => {
    onSaved();
    onClose();
  });
  if (!loaded) return <p className="text-ink-3">読み込み中…</p>;
  if (!loaded.data) return <Notice>{loaded.error}</Notice>;
  const choice = loaded.data;
  const value = picked ?? choice.current ?? choice.suggested ?? NONE;
  return (
    <>
      {error && <Notice>{error}</Notice>}
      <SiteChoices
        name="gsc"
        options={choice.candidates.map((url) => ({ value: url, label: url }))}
        value={value}
        onChange={setPicked}
        demo={demo}
        badge={(option) =>
          option === choice.suggested && <span className="ml-auto shrink-0 text-xs text-ink-3">同じドメイン</span>
        }
      />
      <Footer
        demo={demo}
        busy={busy}
        onCancel={onClose}
        onSave={() =>
          save(() => api(`/api/sites/${site.id}/gsc`, { method: "PUT", json: { site_url: value || null } }))
        }
      />
    </>
  );
}

// --- キーで見る連携（Bing の API キー・Cloudflare の API トークン・Buffer の API キー）-----------------------
// キーを選び（または新しく入れ）、そのキーで見られる紐づけ先から選ぶ。キーは顧客ごとに複数持て、画面には名前と末尾4文字だけを出す。
// Bing・Cloudflare・Buffer は、言葉と取り先だけが違う（ダイアログは KeyLinkDialog で共通。API も共通。src/glance/keys.py）

type KeyLink = {
  name: string; // ラジオの名前
  title: string; // ダイアログの題
  description: (siteName: string) => string; // ダイアログの説明
  keysPath: string; // 保存済みのキーの一覧（base からの道）。保存は POST、入れ直しは PUT {keysPath}/{id}
  targetsPath: string; // そのキーで見られる紐づけ先（{keysPath}/{id}/{targetsPath}）
  linkedKeyId: (site: Site) => number | null;
  linkedTarget: (site: Site) => string | null;
  save: (site: Site, keyId: number, target: string | null) => Promise<unknown>;
  words: {
    key: string; // 欄の見出し（API キー・API トークン）
    keyName: string; // 名前の欄（キーの名前）
    keyNamePlaceholder: string;
    secretPlaceholder: string;
    addKey: string; // 新しいキーを追加
    saveKey: string; // キーを保存
    target: string; // 紐づけ先（サイト・ドメイン）
    steps: string[]; // キーの作り方（相手のサイトの画面での手順）
    note: string; // 保存したキーの扱い
  };
};

export const BING: KeyLink = {
  name: "bing",
  title: "Bing を設定",
  description: (siteName) => `Bing Webmaster Tools の API キーで見られるサイトから、「${siteName}」に紐づけるサイトを選びます。`,
  keysPath: "/bing/keys",
  targetsPath: "sites",
  linkedKeyId: (site) => site.links.bing_key_id,
  linkedTarget: (site) => site.links.bing_site_url,
  save: (site, keyId, target) =>
    api(`/api/sites/${site.id}/bing`, { method: "PUT", json: { key_id: keyId, site_url: target } }),
  words: {
    key: "API キー",
    keyName: "キーの名前",
    keyNamePlaceholder: "名前（例: 会社のサイト用）",
    secretPlaceholder: "API キーを貼り付ける",
    addKey: "新しいキーを追加",
    saveKey: "キーを保存",
    target: "サイト",
    steps: ["Bing Webmaster Tools の「設定」→「API アクセス」を開く", "「API キー」を作り、出たキーを上の欄に貼る"],
    note: "保存したキーは、末尾4文字だけを出します。「入れ直す」で替えると、そのキーを使う全サイトに効きます。",
  },
};

// Cloudflare の API トークン（docs/01_design/screen_design.md §4・§9）。紐づけ先はドメイン（ゾーン）
export const CLOUDFLARE: KeyLink = {
  name: "cloudflare",
  title: "Cloudflare を設定",
  description: (siteName) => `Cloudflare の API トークンで見られるドメインから、「${siteName}」に紐づけるドメインを選びます。`,
  keysPath: "/cloudflare/tokens",
  targetsPath: "zones",
  linkedKeyId: (site) => site.links.cloudflare_token_id,
  linkedTarget: (site) => site.links.cloudflare_zone,
  save: (site, keyId, target) =>
    api(`/api/sites/${site.id}/cloudflare`, { method: "PUT", json: { token_id: keyId, zone: target } }),
  words: {
    key: "API トークン",
    keyName: "トークンの名前",
    keyNamePlaceholder: "名前（例: 会社のサイトの Cloudflare）",
    secretPlaceholder: "API トークンを貼り付ける",
    addKey: "新しいトークンを追加",
    saveKey: "トークンを保存",
    target: "ドメイン",
    steps: [
      "Cloudflare で、右上の人の印 →「マイプロフィール」→「API トークン」→「トークンを作成」→ カスタムトークンを始める",
      "「分析とログ」の「アカウント分析」と「Radar」の「読み取り」に印を付ける",
      "「DNS とゾーン」の「レジストラ: ドメイン」の「読み取り」に印を付ける（設定でドメインを選ぶのに使う）",
      "トークンを作り、出たトークンを上の欄に貼る（表示は1回だけ）",
    ],
    note: "トークンは Cloudflare のアカウントごとに1つ作ります。保存したトークンは、末尾4文字だけを出します。「入れ直す」で替えると、そのトークンを使う全サイトに効きます。",
  },
};

// Buffer の API キー（SNS の画面。docs/01_design/sns_design.md §4）。紐づけ先は組織（値は ID、画面には名前と中の SNS）で、
// 組織の中の X・Threads の投稿を全部使う
export const BUFFER: KeyLink = {
  name: "buffer",
  title: "Buffer を設定",
  description: (siteName) =>
    `Buffer の API キーで見られる組織から、「${siteName}」に紐づける組織を選びます。組織の中の SNS の投稿を全部使います。`,
  keysPath: "/buffer/keys",
  targetsPath: "organizations",
  linkedKeyId: (site) => site.links.buffer_key_id,
  linkedTarget: (site) => site.links.buffer_organization,
  save: (site, keyId, target) =>
    api(`/api/sites/${site.id}/buffer`, { method: "PUT", json: { key_id: keyId, organization: target } }),
  words: {
    key: "API キー",
    keyName: "キーの名前",
    keyNamePlaceholder: "名前（例: 会社のサイトの Buffer）",
    secretPlaceholder: "API キーを貼り付ける",
    addKey: "新しいキーを追加",
    saveKey: "キーを保存",
    target: "組織",
    steps: ["Buffer（publish.buffer.com）の「Settings」→「API」を開く", "API キーを作り、出たキーを上の欄に貼る"],
    note: "投稿の数字は、個人用の API キーでしか読めません。保存したキーは、末尾4文字だけを出します。「入れ直す」で替えると、そのキーを使う全サイトに効きます。",
  },
};

export function KeyLinkDialog({ link, site, base, demo, onClose, onSaved }: DialogProps & { link: KeyLink }) {
  return (
    <LinkDialog open={site !== null} onClose={onClose} title={link.title} description={link.description(site?.name ?? "")}>
      {site && <KeyLinkBody key={site.id} link={link} site={site} base={base} demo={demo} onClose={onClose} onSaved={onSaved} />}
    </LinkDialog>
  );
}

const NEW_KEY = "new";
type KeyChoice = number | typeof NEW_KEY;

function KeyLinkBody({ link, site, base, demo, onClose, onSaved }: DialogProps & { link: KeyLink; site: Site }) {
  const loadedKeys = useData<SavedKey[]>(`${base}${link.keysPath}`);
  const [added, setAdded] = useState<SavedKey[]>([]); // このダイアログで保存したキー
  const [picked, setPicked] = useState<KeyChoice | null>(null);
  const [pickedSite, setPickedSite] = useState<string | null>(null);
  // キーを保存・入れ直したら、そのキーで見られる紐づけ先を取り直す（入れ直しは同じ url なので、印を増やす）
  const [sitesReload, setSitesReload] = useState(0);
  const keys = loadedKeys?.data ? [...loadedKeys.data.filter((k) => !added.some((a) => a.id === k.id)), ...added] : null;
  const linkedKey = link.linkedKeyId(site);
  const keyChoice = picked ?? linkedKey ?? keys?.[0]?.id ?? NEW_KEY;
  const loadedSites = useData<LinkTarget[]>(
    keys && keyChoice !== NEW_KEY ? `${base}${link.keysPath}/${keyChoice}/${link.targetsPath}` : null,
    sitesReload,
  );
  const sites = loadedSites?.data ?? null;
  const current = keyChoice === linkedKey ? link.linkedTarget(site) : null;
  const siteValue =
    pickedSite !== null && (pickedSite === NONE || sites?.some((t) => t.value === pickedSite)) ? pickedSite : (current ?? NONE);
  const { busy, error, save } = useSave(() => {
    onSaved();
    onClose();
  });

  // キーを選び直したら、紐づけ先は選び直す（初めは、そのキーで紐づけている先）
  function pickKey(choice: KeyChoice) {
    setPicked(choice);
    setPickedSite(null);
  }

  function keySaved(key: SavedKey) {
    setAdded((prev) => [...prev.filter((k) => k.id !== key.id), key]);
    pickKey(key.id);
    setSitesReload((n) => n + 1);
  }

  if (!loadedKeys) return <p className="text-ink-3">読み込み中…</p>;
  if (!keys) return <Notice>{loadedKeys.error}</Notice>;
  return (
    <>
      {error && <Notice>{error}</Notice>}
      <KeyPicker link={link} keys={keys} value={keyChoice} demo={demo} onPick={pickKey} onKeySaved={keySaved} />

      {keyChoice === NEW_KEY ? (
        <p className="text-ink-3">
          {link.words.key}を保存すると、そのキーで見られる{link.words.target}が出ます。
        </p>
      ) : !loadedSites ? (
        <p className="text-ink-3">読み込み中…</p>
      ) : !sites ? (
        <Notice>{loadedSites.error}</Notice>
      ) : (
        <SiteChoices
          name={link.name}
          options={sites}
          value={siteValue}
          onChange={setPickedSite}
          demo={demo}
          legend={link.words.target}
        />
      )}

      <Footer
        demo={demo}
        busy={busy}
        disabled={keyChoice === NEW_KEY}
        onCancel={onClose}
        onSave={() => keyChoice !== NEW_KEY && save(() => link.save(site, keyChoice, siteValue || null))}
      />
    </>
  );
}

// 使うキーを選ぶ。選んだキーは入れ直せ、最後の「新しいキーを追加」で名前を付けて入れる。
// 保存したキー（新しく入れた・入れ直した）は onKeySaved で返す
function KeyPicker({
  link,
  keys,
  value,
  demo,
  onPick,
  onKeySaved,
}: {
  link: KeyLink;
  keys: SavedKey[];
  value: KeyChoice;
  demo: boolean;
  onPick: (choice: KeyChoice) => void;
  onKeySaved: (key: SavedKey) => void;
}) {
  const [rekeying, setRekeying] = useState(false);
  const words = link.words;

  function pick(choice: KeyChoice) {
    setRekeying(false);
    onPick(choice);
  }

  function saved(key: SavedKey) {
    setRekeying(false);
    onKeySaved(key);
  }

  return (
    <fieldset disabled={demo} title={demo ? LOCKED : undefined} className="space-y-2">
      <legend className="mb-1.5 text-xs font-medium text-ink-3">{words.key}</legend>
      <ul className="divide-y rounded-lg border">
        {keys.map((key) => (
          <li key={key.id} className="px-3 py-2 text-sm">
            <div className="flex items-center gap-2.5">
              <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2.5 in-disabled:cursor-default">
                <input
                  type="radio"
                  name={`${link.name}-key`}
                  checked={value === key.id}
                  onChange={() => pick(key.id)}
                  className="accent-ink"
                />
                <span className="truncate">{key.name}</span>
                <span className="shrink-0 text-xs text-ink-3 tabular-nums">末尾 {key.last4}</span>
              </label>
              {value === key.id && !rekeying && (
                <Button variant="outline" size="xs" onClick={() => setRekeying(true)}>
                  入れ直す
                </Button>
              )}
            </div>
            {value === key.id && rekeying && (
              <KeyForm
                words={words}
                submitLabel="入れ直す"
                onCancel={() => setRekeying(false)}
                onSubmit={(_name, secret) =>
                  api<SavedKey>(`/api${link.keysPath}/${key.id}`, { method: "PUT", json: { secret } }).then(saved)
                }
              />
            )}
          </li>
        ))}
        <li className="px-3 py-2 text-sm">
          <label className="flex cursor-pointer items-center gap-2.5 in-disabled:cursor-default">
            <input
              type="radio"
              name={`${link.name}-key`}
              checked={value === NEW_KEY}
              onChange={() => pick(NEW_KEY)}
              className="accent-ink"
            />
            {words.addKey}
          </label>
          {value === NEW_KEY && (
            <KeyForm
              words={words}
              withName
              submitLabel={words.saveKey}
              onSubmit={(name, secret) =>
                api<SavedKey>(`/api${link.keysPath}`, { method: "POST", json: { name, secret } }).then(saved)
              }
            />
          )}
        </li>
      </ul>
      <div className="space-y-1 text-xs text-ink-3">
        <p>{words.key}の作り方</p>
        <ol className="list-decimal space-y-0.5 pl-5">
          {words.steps.map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
        <p>{words.note}</p>
      </div>
    </fieldset>
  );
}

// キーを入れる欄。名前は新しいキーのときだけ。保存したら呼び出し元が欄を閉じる
function KeyForm({
  words,
  withName = false,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  words: KeyLink["words"];
  withName?: boolean;
  submitLabel: string;
  onSubmit: (name: string, key: string) => Promise<unknown>;
  onCancel?: () => void;
}) {
  const [name, setName] = useState("");
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await onSubmit(name.trim(), key.trim());
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  return (
    <div className="mt-2 space-y-2 pl-6">
      {error && <Notice>{error}</Notice>}
      {withName && (
        <Input
          aria-label={words.keyName}
          placeholder={words.keyNamePlaceholder}
          value={name}
          maxLength={100}
          onChange={(e) => setName(e.target.value)}
        />
      )}
      <div className="flex gap-2">
        <Input
          aria-label={words.key}
          type="password"
          autoComplete="off"
          placeholder={words.secretPlaceholder}
          value={key}
          onChange={(e) => setKey(e.target.value)}
        />
        <Button
          variant="outline"
          disabled={busy || !key.trim() || (withName && !name.trim())}
          onClick={submit}
        >
          {busy ? "確かめ中…" : submitLabel}
        </Button>
        {onCancel && (
          <Button variant="ghost" onClick={onCancel}>
            やめる
          </Button>
        )}
      </div>
    </div>
  );
}
