import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/roleAccess.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const { canAccessPageForRole } = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);

test("guests can browse public pages and open password recovery", () => {
  for (const page of ["dashboard", "classes", "branches", "trainers", "recovery"]) {
    assert.equal(canAccessPageForRole(null, page), true, page);
  }
  assert.equal(canAccessPageForRole(null, "bookings"), false);
  assert.equal(canAccessPageForRole(null, "adminPayments"), false);
});

test("members get personal pages but not management pages", () => {
  for (const page of ["bookings", "payments", "reviews", "checkout", "guestPass", "memberships", "profile"]) {
    assert.equal(canAccessPageForRole("member", page), true, page);
  }
  for (const page of ["users", "manageClasses", "attendance", "adminBookings", "adminPayments"]) {
    assert.equal(canAccessPageForRole("member", page), false, page);
  }
});

test("Staff can manage classes and read attendance but cannot redeem or view guest passes", () => {
  for (const page of ["manageClasses", "attendance", "memberships", "branches", "trainers"]) {
    assert.equal(canAccessPageForRole("staff", page), true, page);
  }
  for (const page of ["bookings", "payments", "reviews", "checkout", "guestPass", "users", "adminBookings", "adminPayments"]) {
    assert.equal(canAccessPageForRole("staff", page), false, page);
  }
  assert.equal(canAccessPageForRole("staff", "support"), false, "private member feedback is not a Staff page");
});

test("Admin can open management pages and guest pass history but Member-only payment and booking pages remain scoped", () => {
  for (const page of ["users", "manageClasses", "attendance", "adminBookings", "adminPayments", "memberships", "support", "guestPass"]) {
    assert.equal(canAccessPageForRole("admin", page), true, page);
  }
  for (const page of ["bookings", "payments", "reviews", "checkout"]) {
    assert.equal(canAccessPageForRole("admin", page), false, page);
  }
});

test("Trainer remains limited to the Trainer account area", () => {
  for (const page of ["dashboard", "profile", "notifications"]) {
    assert.equal(canAccessPageForRole("trainer", page), true, page);
  }
  for (const page of ["classes", "branches", "bookings", "payments", "manageClasses", "attendance", "users", "support"]) {
    assert.equal(canAccessPageForRole("trainer", page), false, page);
  }
});
