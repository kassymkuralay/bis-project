import type { Membership } from "./types";

/** Add whole calendar months with the same end-of-month clamping as FastAPI. */
export function addMembershipMonths(startDate: string, months: number): string | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(startDate);
  if (!match || !Number.isInteger(months) || months < 0) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const source = new Date(Date.UTC(year, month - 1, day));
  if (month < 1 || month > 12 || source.getUTCFullYear() !== year || source.getUTCMonth() !== month - 1 || source.getUTCDate() !== day) {
    return null;
  }
  const monthIndex = year * 12 + month - 1 + months;
  const targetYear = Math.floor(monthIndex / 12);
  const targetMonth = monthIndex % 12;
  const lastDay = new Date(Date.UTC(targetYear, targetMonth + 1, 0)).getUTCDate();
  const targetDay = Math.min(day, lastDay);
  return `${String(targetYear).padStart(4, "0")}-${String(targetMonth + 1).padStart(2, "0")}-${String(targetDay).padStart(2, "0")}`;
}

/** Match the backend's inclusive membership dates and branch access policy. */
export function membershipCoversClassDate(
  membership: Membership,
  classDate: string,
  branchId: number,
): boolean {
  if (membership.status !== "active") return false;
  const currentBranchAllowed = membership.access_scope === "all_branches" ||
    (membership.access_scope === "single_branch" && membership.branch_id === branchId);
  if (membership.start_date && membership.end_date &&
    membership.start_date <= classDate && membership.end_date >= classDate && currentBranchAllowed) {
    return true;
  }

  const effectiveOn = membership.scheduled_effective_on;
  const scheduledDuration = membership.scheduled_duration_months;
  if (!effectiveOn || !membership.scheduled_plan_id || effectiveOn > classDate || scheduledDuration == null) {
    return false;
  }
  const scheduledEnd = addMembershipMonths(effectiveOn, scheduledDuration);
  const scheduledBranchAllowed = membership.scheduled_access_scope === "all_branches" ||
    (membership.scheduled_access_scope === "single_branch" && membership.scheduled_branch_id === branchId);
  return Boolean(scheduledEnd && classDate <= scheduledEnd && scheduledBranchAllowed);
}
