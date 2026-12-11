import { en } from "./locales/en";

export type MessageKey = keyof typeof en;
export type Messages = Record<MessageKey, string>;
export type Params = Record<string, unknown>;

/** 화면에서 고를 수 있는 언어. 일본어 · 중국어(locales/ja.ts · zh.ts)는 2026-12-11부터 목록에서 빼고 보관만 한다(고치지 않음). */
export const LOCALES = [
  { code: "en", label: "English" },
  { code: "ko", label: "한국어" },
] as const;

export type Locale = (typeof LOCALES)[number]["code"];
export const DEFAULT_LOCALE: Locale = "en";

/** 저장된 값이 우리가 아는 언어인지. */
export function isLocale(value: unknown): value is Locale {
  return LOCALES.some((l) => l.code === value);
}

/** 처음 열 때 언어: 고른 적이 있으면 그 언어, 없으면 브라우저 언어 순서대로(ko · en), 그것도 없으면 영어. 예전에 고른 일본어 · 중국어는 영어로. */
export function pickLocale(saved: unknown, languages: readonly string[]): Locale {
  if (isLocale(saved)) return saved;
  for (const language of languages) {
    const tag = language.toLowerCase();
    if (tag.startsWith("ko")) return "ko";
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
