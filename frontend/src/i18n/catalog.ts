import { en } from "./locales/en";
import { ja } from "./locales/ja";
import { ko } from "./locales/ko";
import { zh } from "./locales/zh";
import type { Locale, Messages } from "./messages";

export const CATALOG: Record<Locale, Messages> = { en, ko, "zh-CN": zh, ja };
