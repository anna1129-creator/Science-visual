import { en } from "./locales/en";

export type MessageKey = keyof typeof en;
export type Messages = Record<MessageKey, string>;
export type Params = Record<string, unknown>;

export const LOCALES = [
  { code: "en", label: "English" },
  { code: "ko", label: "한국어" },
  { code: "zh-CN", label: "简体中文" },
  { code: "ja", label: "日本語" },
] as const;

export type Locale = (typeof LOCALES)[number]["code"];
export const DEFAULT_LOCALE: Locale = "en";

/** 저장된 값이 우리가 아는 언어인지. */
export function isLocale(value: unknown): value is Locale {
  return LOCALES.some((l) => l.code === value);
}

/** 처음 열 때 언어: 고른 적이 있으면 그 언어, 없으면 브라우저 언어 순서대로(ko · ja · zh · en), 그것도 없으면 영어. */
export function pickLocale(saved: unknown, languages: readonly string[]): Locale {
  if (isLocale(saved)) return saved;
  for (const language of languages) {
    const tag = language.toLowerCase();
    if (tag.startsWith("ko")) return "ko";
    if (tag.startsWith("ja")) return "ja";
    if (tag.startsWith("zh")) return "zh-CN";
    if (tag.startsWith("en")) return "en";
  }
  return DEFAULT_LOCALE;
}

/** 값 하나를 글로. 배열은 쉼표로, 숫자는 그대로. */
export function paramText(value: unknown): string {
  if (Array.isArray(value)) return value.map(paramText).join(", ");
  if (value === null || value === undefined) return "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

/** {name} 자리 채우기. 값이 없으면 자리 표시를 그대로 둔다. */
export function fill(template: string, params: Params = {}): string {
  return template.replace(/\{(\w+)\}/g, (match, name: string) => (name in params ? paramText(params[name]) : match));
}

/** 서버 코드 → 번역 키. 없는 코드는 null. */
export function dynamicKey(messages: Messages, prefix: string, code: string): MessageKey | null {
  const key = `${prefix}.${code}`;
  return key in messages ? (key as MessageKey) : null;
}

/** 글 안의 {이름} 목록. */
export function placeholders(template: string): string[] {
  return [...template.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
}
