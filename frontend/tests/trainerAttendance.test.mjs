import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/trainerAttendance.ts", import.meta.url), "utf8");

async function loadHelpers() {
  const withApiStub = source.replace(
    'import { ApiError } from "./api";',
    "class ApiError extends Error { constructor(message, status) { super(message); this.status = status; } }",
  );
  const compiled = ts.transpileModule(withApiStub, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  return import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);
}

test("Trainer navigation stays limited to the dashboard and notifications, with no manual attendance authority", async () => {
  const { trainerNavigationPages, canManageAttendanceForRole } = await loadHelpers();
  assert.deepEqual(trainerNavigationPages, ["dashboard", "notifications"]);
  assert.equal(canManageAttendanceForRole("trainer"), false);
  assert.equal(canManageAttendanceForRole("admin"), true);
  assert.equal(canManageAttendanceForRole("staff"), false);
  assert.equal(canManageAttendanceForRole("member"), false);
});

test("Trainer dashboard summary reflects real booking, seat and attendance counts", async () => {
  const { trainerSessionSummary } = await loadHelpers();
  assert.deepEqual(trainerSessionSummary({ booked_count: 8, capacity: 12, available_seats: 4, attended_count: 5 }), {
    booked: "8/12", available: 4, attended: 5,
  });
});

test("Member check-in is shown only for confirmed, eligible attendance entries", async () => {
  const { memberCanCheckIn, attendanceTranslationKey } = await loadHelpers();
  assert.equal(memberCanCheckIn({ can_check_in: true, status: "not_checked_in" }), true);
  assert.equal(memberCanCheckIn({ can_check_in: false, status: "not_checked_in" }), false);
  assert.equal(memberCanCheckIn({ can_check_in: true, status: "attended" }), false);
  assert.equal(attendanceTranslationKey("no_show"), "attendanceNoShow");
  assert.equal(attendanceTranslationKey("attended"), "attendanceAttended");
});
