import type { Language } from "./types";

const kazakhMonthsLong = ["қаңтар", "ақпан", "наурыз", "сәуір", "мамыр", "маусым", "шілде", "тамыз", "қыркүйек", "қазан", "қараша", "желтоқсан"];
const kazakhMonthsShort = ["қаң", "ақп", "нау", "сәу", "мам", "мау", "шіл", "там", "қыр", "қаз", "қар", "жел"];
const kazakhWeekdaysLong = ["жексенбі", "дүйсенбі", "сейсенбі", "сәрсенбі", "бейсенбі", "жұма", "сенбі"];
const kazakhWeekdaysShort = ["жек", "дүй", "сей", "сәр", "бей", "жұм", "сен"];

export function formatLocalizedDate(date: Date, language: Language, options: Intl.DateTimeFormatOptions = {}): string {
  if (language !== "kk") {
    const locale = language === "en" ? "en-US" : "ru-RU";
    return new Intl.DateTimeFormat(locale, options).format(date);
  }

  const resolved: Intl.DateTimeFormatOptions = { ...options };
  if (options.dateStyle) {
    const styleParts: Record<NonNullable<Intl.DateTimeFormatOptions["dateStyle"]>, Intl.DateTimeFormatOptions> = {
      full: { weekday: "long", day: "numeric", month: "long", year: "numeric" },
      long: { day: "numeric", month: "long", year: "numeric" },
      medium: { day: "numeric", month: "short", year: "numeric" },
      short: { day: "2-digit", month: "2-digit", year: "2-digit" },
    };
    Object.assign(resolved, styleParts[options.dateStyle]);
    delete resolved.dateStyle;
  }
  if (options.timeStyle) {
    Object.assign(resolved, { hour: "2-digit", minute: "2-digit" });
    delete resolved.timeStyle;
  }

  const day = resolved.day ? new Intl.NumberFormat("en-US", { minimumIntegerDigits: resolved.day === "2-digit" ? 2 : 1 }).format(date.getDate()) : "";
  const month = resolved.month
    ? resolved.month === "numeric" || resolved.month === "2-digit"
      ? new Intl.NumberFormat("en-US", { minimumIntegerDigits: resolved.month === "2-digit" ? 2 : 1 }).format(date.getMonth() + 1)
      : (resolved.month === "long" ? kazakhMonthsLong : kazakhMonthsShort)[date.getMonth()]
    : "";
  const year = resolved.year ? new Intl.NumberFormat("en-US", { minimumIntegerDigits: resolved.year === "2-digit" ? 2 : 1, useGrouping: false }).format(resolved.year === "2-digit" ? date.getFullYear() % 100 : date.getFullYear()) : "";
  const weekday = resolved.weekday ? (resolved.weekday === "long" ? kazakhWeekdaysLong : kazakhWeekdaysShort)[date.getDay()] : "";
  const monthIsNumeric = resolved.month === "numeric" || resolved.month === "2-digit";
  const dateText = monthIsNumeric
    ? [day, month, year].filter(Boolean).join(".")
    : [day, month, year].filter(Boolean).join(" ");
  const timeOptions: Intl.DateTimeFormatOptions = {};
  if (resolved.hour) timeOptions.hour = resolved.hour;
  if (resolved.minute) timeOptions.minute = resolved.minute;
  if (resolved.second) timeOptions.second = resolved.second;
  const timeText = Object.keys(timeOptions).length ? new Intl.DateTimeFormat("en-GB", timeOptions).format(date) : "";
  const dateWithWeekday = dateText && weekday ? `${weekday}, ${dateText}` : dateText;
  return [dateWithWeekday, timeText].filter(Boolean).join(", ");
}
