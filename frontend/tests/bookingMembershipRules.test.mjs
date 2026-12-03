import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

async function loadTypeScript(path) {
  const source = await readFile(new URL(path, import.meta.url), "utf8");
  const compiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  return import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);
}

const [bookingRules, membershipDates, dateFormat] = await Promise.all([
  loadTypeScript("../src/bookingRules.ts"),
  loadTypeScript("../src/membershipDates.ts"),
  loadTypeScript("../src/dateFormat.ts"),
]);

test("member cancellation is available strictly before class start only", () => {
  const start = Date.parse("2026-12-03T10:00:00+05:00");
  assert.equal(bookingRules.canCancelBooking("2026-12-03T10:00:00+05:00", start - 1), true);
  assert.equal(bookingRules.canCancelBooking("2026-12-03T10:00:00+05:00", start), false);
  assert.equal(bookingRules.canCancelBooking("2026-12-03T10:00:00+05:00", start + 1), false);
  assert.equal(bookingRules.canCancelBooking("invalid", start - 1), false);
  assert.equal(bookingRules.canCancelBooking(null, start - 1), false);
});

test("a class remains active until its scheduled end time", () => {
  const startsAt = "2026-12-03T10:00:00Z";
  const endsAt = "2026-12-03T11:00:00Z";
  assert.equal(bookingRules.classCompletionTimestamp(startsAt, endsAt), Date.parse(endsAt));
  assert.equal(bookingRules.classCompletionTimestamp(startsAt, null), Date.parse(startsAt));
  assert.equal(bookingRules.classCompletionTimestamp("invalid", null), null);
});

test("membership date boundaries and month-end clamping match backend policy", () => {
  assert.equal(membershipDates.addMembershipMonths("2026-12-03", 1), "2027-01-03");
  assert.equal(membershipDates.addMembershipMonths("2027-01-31", 1), "2027-02-28");
  assert.equal(membershipDates.addMembershipMonths("2028-01-31", 1), "2028-02-29");
  assert.equal(membershipDates.addMembershipMonths("2027-02-30", 1), null);

  const membership = {
    status: "active", access_scope: "all_branches", branch_id: null,
    start_date: "2026-12-03", end_date: "2027-01-03",
  };
  assert.equal(membershipDates.membershipCoversClassDate(membership, "2027-01-03", 1), true);
  assert.equal(membershipDates.membershipCoversClassDate(membership, "2027-01-04", 1), false);
  assert.equal(membershipDates.membershipCoversClassDate({ ...membership, status: "expired" }, "2026-12-20", 1), false);
  assert.equal(membershipDates.membershipCoversClassDate({ ...membership, access_scope: "single_branch", branch_id: 2 }, "2026-12-20", 1), false);
});

test("scheduled membership and class date use the Almaty calendar day", () => {
  const classStart = "2026-12-02T20:00:00Z"; // 01:00 on Dec 3 in Almaty.
  const classDay = dateFormat.almatyDateKey(classStart);
  assert.equal(classDay, "2026-12-03");
  const scheduled = {
    status: "active", access_scope: "all_branches", branch_id: null,
    start_date: "2026-11-03", end_date: "2026-12-03",
    scheduled_plan_id: 7, scheduled_effective_on: "2026-12-04",
    scheduled_duration_months: 1, scheduled_access_scope: "single_branch", scheduled_branch_id: 1,
  };
  assert.equal(membershipDates.membershipCoversClassDate(scheduled, classDay, 1), true);
  assert.equal(membershipDates.membershipCoversClassDate(scheduled, "2026-12-04", 1), true);
  assert.equal(membershipDates.membershipCoversClassDate(scheduled, "2026-12-04", 2), false);
});
