import type { Language } from "./types";
import { ar } from "./i18n/ar";
import { en } from "./i18n/en";

export type { Language };
export { ar, en };

export const STRINGS: Record<Language, Record<string, string>> = {
  ar,
  en,
};
