/** Shared member-side booking rules; the backend remains authoritative. */
export function canCancelBooking(startsAt: string | null | undefined, now = Date.now()): boolean {
  if (!startsAt) return false;
  const start = Date.parse(startsAt);
  return Number.isFinite(start) && start > now;
}

/** Prefer the scheduled end; only use the start when the API has no end time. */
export function classCompletionTimestamp(startsAt: string | null | undefined, endsAt: string | null | undefined): number | null {
  const end = endsAt ? Date.parse(endsAt) : Number.NaN;
  if (Number.isFinite(end)) return end;
  const start = startsAt ? Date.parse(startsAt) : Number.NaN;
  return Number.isFinite(start) ? start : null;
}
