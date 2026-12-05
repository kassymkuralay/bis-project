import type { messages } from "./i18n";
import type { Language } from "./types";

type ClassLabelTranslations = Pick<typeof messages.en,
  "difficultyLow" | "difficultyMedium" | "difficultyHard" |
  "classCountOne" | "classCountFew" | "classCountMany"
>;

const knownDifficulties = new Map<string, keyof Pick<ClassLabelTranslations,
  "difficultyLow" | "difficultyMedium" | "difficultyHard"
>>([
  ["low", "difficultyLow"],
  ["medium", "difficultyMedium"],
  ["hard", "difficultyHard"],
]);

/** Translate known database codes while leaving staff-entered custom labels intact. */
export function localizedDifficulty(value: string | null | undefined, t: ClassLabelTranslations): string {
  const label = value?.trim();
  if (!label) return "";
  const key = knownDifficulties.get(label.toLocaleLowerCase());
  return key ? t[key] : label;
}

/** Format the schedule count with natural English, Russian, or Kazakh plural forms. */
export function formatClassCount(count: number, language: Language, t: ClassLabelTranslations): string {
  const category = new Intl.PluralRules(language).select(Math.abs(count));
  const label = category === "one"
    ? t.classCountOne
    : category === "few"
      ? t.classCountFew
      : t.classCountMany;
  return `${count} ${label}`;
}
