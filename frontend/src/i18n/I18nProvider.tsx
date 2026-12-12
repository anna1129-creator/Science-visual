"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { ApiError } from "@/lib/api/client";
import { CATALOG } from "./catalog";
import { DEFAULT_LOCALE, dynamicKey, fill, isLocale, pickLocale, type Locale, type MessageKey, type Params } from "./messages";

const STORAGE_KEY = "svs.locale";

interface I18n {
  locale: Locale;
  setLocale: (locale: Locale) => void;
  t: (key: MessageKey, params?: Params) => string;
  tCode: (prefix: "issue" | "error" | "event" | "jobs.status" | "step" | `chiral.${string}` | `publication.${string}` | `composed.${string}`, code: string, params?: Params) => string;
  tError: (error: unknown) => string;
}

const Context = createContext<I18n | null>(null);

function readSaved(): Locale {
  let saved: string | null = null;
  try {
    saved = window.localStorage.getItem(STORAGE_KEY);
  } catch {
    saved = null;
  }
  const languages = typeof navigator !== "undefined" ? (navigator.languages?.length ? navigator.languages : [navigator.language]) : [];
  return pickLocale(saved, languages.filter(Boolean));
}

/** 화면 언어. 고른 적이 없으면 브라우저 언어를 따르고(없으면 영어), 고른 언어는 이 브라우저에 기억한다. */
export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(DEFAULT_LOCALE);

  useEffect(() => {
    setLocaleState(readSaved());
  }, []);

  useEffect(() => {
    document.documentElement.lang = locale;
  }, [locale]);

  const setLocale = useCallback((next: Locale) => {
    setLocaleState(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, next);
    } catch {
      /* 저장이 막혀도 이번 화면에서는 바뀐 언어를 쓴다 */
    }
  }, []);

  const value = useMemo<I18n>(() => {
    const messages = CATALOG[locale];
    const t = (key: MessageKey, params?: Params) => fill(messages[key] ?? CATALOG.en[key] ?? key, params);
    const tCode: I18n["tCode"] = (prefix, code, params) => {
      const key = dynamicKey(messages, prefix, code);
      return key ? fill(messages[key], params) : `${code}${params && Object.keys(params).length ? ` ${JSON.stringify(params)}` : ""}`;
    };
    const tError = (error: unknown) => {
      if (error instanceof ApiError) return tCode("error", error.code, error.params);
      return error instanceof Error ? error.message : String(error);
    };
    return { locale, setLocale, t, tCode, tError };
  }, [locale, setLocale]);

  return <Context.Provider value={value}>{children}</Context.Provider>;
}

/** 번역 함수 꺼내기. */
export function useI18n(): I18n {
  const value = useContext(Context);
  if (!value) throw new Error("useI18n outside I18nProvider");
  return value;
}
