import type { Language } from "./types";

/** Return one display label per class type, even when stored values differ only by case. */
export function uniqueClassTypeLabels(values: readonly (string | null | undefined)[]): string[] {
  const labels = new Map<string, string>();

  for (const value of values) {
    const label = value?.trim();
    if (!label) continue;

    const key = label.toLocaleLowerCase();
    const current = labels.get(key);
    const initial = Array.from(label)[0];
    const currentInitial = current ? Array.from(current)[0] : undefined;
    const hasTitleCaseInitial = Boolean(initial && initial === initial.toLocaleUpperCase() && initial !== initial.toLocaleLowerCase());
    const currentHasTitleCaseInitial = Boolean(
      currentInitial && currentInitial === currentInitial.toLocaleUpperCase() && currentInitial !== currentInitial.toLocaleLowerCase(),
    );

    if (!current || (hasTitleCaseInitial && !currentHasTitleCaseInitial)) {
      labels.set(key, label);
    }
  }

  return [...labels.values()].sort((first, second) => first.localeCompare(second));
}

type ClassCategory = "yoga" | "pilates" | "strength" | "cardio" | "hardcore";

const localizedCategories: Record<ClassCategory, Record<Language, string>> = {
  yoga: { en: "Yoga", ru: "Йога", kk: "Йога" },
  pilates: { en: "Pilates", ru: "Пилатес", kk: "Пилатес" },
  strength: { en: "Strength Training", ru: "Силовая тренировка", kk: "Күш жаттығулары" },
  cardio: { en: "Cardio", ru: "Кардио", kk: "Кардио" },
  hardcore: { en: "Hardcore", ru: "Интенсивная тренировка", kk: "Қарқынды жаттығу" },
};

export function classCategory(value: string | null | undefined): ClassCategory | null {
  const normalized = value?.trim().toLocaleLowerCase();
  if (!normalized) return null;
  if (/yoga/.test(normalized)) return "yoga";
  if (/pilates/.test(normalized)) return "pilates";
  if (/cardio/.test(normalized)) return "cardio";
  if (/hardcore/.test(normalized)) return "hardcore";
  if (/strength|weight/.test(normalized)) return "strength";
  return null;
}

export function classArtworkPath(classType: string | null | undefined, title = ""): string | null {
  const category = classCategory(`${classType ?? ""} ${title}`);
  if (category === "strength") return "/images/home-studio.jpg";
  return category ? `/images/class-${category}.jpg` : null;
}

export function localizedClassType(value: string | null | undefined, language: Language): string {
  const trimmed = value?.trim();
  if (!trimmed) return "";
  const category = classCategory(trimmed);
  return category ? localizedCategories[category][language] : trimmed;
}
