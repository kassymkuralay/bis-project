import type { AttendanceStatus, MemberAttendance, TrainerClassSession } from "./types";
import { ApiError } from "./api";
import type { messages } from "./i18n";

type Translations = typeof messages.en;

export const trainerNavigationPages = ["dashboard", "notifications"] as const;

export function canManageAttendanceForRole(role: "member" | "trainer" | "staff" | "admin"): boolean {
  return role === "trainer" || role === "admin";
}

export function memberCanCheckIn(item: MemberAttendance): boolean {
  return item.can_check_in && item.status === "not_checked_in";
}

export function trainerSessionSummary(session: TrainerClassSession) {
  return {
    booked: `${session.booked_count}/${session.capacity}`,
    available: session.available_seats,
    attended: session.attended_count,
  };
}

export function attendanceTranslationKey(status: AttendanceStatus):
  | "attendanceNotCheckedIn"
  | "attendanceAttended"
  | "attendanceNoShow" {
  if (status === "attended") return "attendanceAttended";
  if (status === "no_show") return "attendanceNoShow";
  return "attendanceNotCheckedIn";
}

export function localizedAttendanceError(reason: unknown, t: Translations): string {
  if (!(reason instanceof ApiError)) return t.networkError;
  const message = reason.message.toLowerCase();
  if (reason.status === 429 || message.includes("too many incorrect")) return t.checkInLocked;
  if (message.includes("incorrect")) return t.checkInInvalid;
  if (message.includes("not made the check-in code")) return t.checkInNotReady;
  if (message.includes("already been checked in")) return t.checkInAlreadyRecorded;
  if (message.includes("only a confirmed booking")) return t.checkInOnlyConfirmed;
  if (message.includes("15 minutes")) return t.checkInCodeUnavailable;
  if (reason.status === 403) return t.errorNoPermission;
  if (reason.status === 503) return t.trainerDashboardLoadError;
  return message.includes("could not be found") ? t.checkInCodeError : t.trainerDashboardLoadError;
}
