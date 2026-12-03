import type { Language } from "./types";

export const APPLICATION_TIME_ZONE = "Asia/Almaty";

const kazakhMonthsLong = ["қаңтар", "ақпан", "наурыз", "сәуір", "мамыр", "маусым", "шілде", "тамыз", "қыркүйек", "қазан", "қараша", "желтоқсан"];
const kazakhMonthsShort = ["қаң", "ақп", "нау", "сәу", "мам", "мау", "шіл", "там", "қыр", "қаз", "қар", "жел"];
const kazakhWeekdaysLong = ["жексенбі", "дүйсенбі", "сейсенбі", "сәрсенбі", "бейсенбі", "жұма", "сенбі"];
const kazakhWeekdaysShort = ["жек", "дүй", "сей", "сәр", "бей", "жұм", "сен"];

export function formatLocalizedDate(date: Date, language: Language, options: Intl.DateTimeFormatOptions = {}): string {
  if (language !== "kk") {
    const locale = language === "en" ? "en-US" : "ru-RU";
    return new Intl.DateTimeFormat(locale, { ...options, timeZone: APPLICATION_TIME_ZONE }).format(date);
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

  const localizedParts = new Intl.DateTimeFormat("en-US", {
    ...resolved,
    timeZone: APPLICATION_TIME_ZONE,
  }).formatToParts(date);
  const part = (type: Intl.DateTimeFormatPartTypes) => localizedParts.find((item) => item.type === type)?.value ?? "";
  const day = part("day");
  const monthNumber = Number(part("month"));
  const month = resolved.month
    ? resolved.month === "numeric" || resolved.month === "2-digit"
      ? part("month")
      : (resolved.month === "long" ? kazakhMonthsLong : kazakhMonthsShort)[monthNumber - 1] ?? ""
    : "";
  const year = part("year");
  const englishWeekdays = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  const englishWeekdaysShort = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  const weekdayValue = part("weekday");
  const weekdayIndex = englishWeekdays.indexOf(weekdayValue) >= 0
    ? englishWeekdays.indexOf(weekdayValue)
    : englishWeekdaysShort.indexOf(weekdayValue);
  const weekday = resolved.weekday && weekdayIndex >= 0
    ? (resolved.weekday === "long" ? kazakhWeekdaysLong : kazakhWeekdaysShort)[weekdayIndex]
    : "";
  const monthIsNumeric = resolved.month === "numeric" || resolved.month === "2-digit";
  const dateText = monthIsNumeric
    ? [day, month, year].filter(Boolean).join(".")
    : [day, month, year].filter(Boolean).join(" ");
  const timeOptions: Intl.DateTimeFormatOptions = {};
  if (resolved.hour) timeOptions.hour = resolved.hour;
  if (resolved.minute) timeOptions.minute = resolved.minute;
  if (resolved.second) timeOptions.second = resolved.second;
  const timeText = Object.keys(timeOptions).length
    ? new Intl.DateTimeFormat("en-GB", { ...timeOptions, timeZone: APPLICATION_TIME_ZONE }).format(date)
    : "";
  const dateWithWeekday = dateText && weekday ? `${weekday}, ${dateText}` : dateText;
  return [dateWithWeekday, timeText].filter(Boolean).join(", ");
}

export function almatyDateKey(value: string | Date): string {
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const parts = new Intl.DateTimeFormat("en-CA", {
    year: "numeric", month: "2-digit", day: "2-digit", timeZone: APPLICATION_TIME_ZONE,
  }).formatToParts(date);
  const field = (name: string) => parts.find((item) => item.type === name)?.value ?? "";
  return `${field("year")}-${field("month")}-${field("day")}`;
}

export function almatyDateTimeLocal(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const parts = new Intl.DateTimeFormat("en-CA", {
    year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: APPLICATION_TIME_ZONE,
  }).formatToParts(date);
  const field = (name: string) => parts.find((item) => item.type === name)?.value ?? "";
  return `${field("year")}-${field("month")}-${field("day")}T${field("hour")}:${field("minute")}`;
}

export function almatyDateTimeToUtcIso(value: string): string {
  // The gym operates in Almaty (UTC+05:00). datetime-local has no timezone,
  // so parse it explicitly as Almaty time instead of the visitor's device time.
  const date = new Date(`${value}:00+05:00`);
  if (Number.isNaN(date.getTime())) throw new RangeError("Enter a valid class date and time.");
  return date.toISOString();
}
