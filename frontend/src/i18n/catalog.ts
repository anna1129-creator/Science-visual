import { en } from "./locales/en";
import { ko } from "./locales/ko";
import type { Locale, Messages } from "./messages";

export const CATALOG: Record<Locale, Messages> = { en, ko };
