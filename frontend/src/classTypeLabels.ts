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
