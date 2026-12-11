import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const css = await readFile(new URL("../src/styles.css", import.meta.url), "utf8");
const dashboard = await readFile(new URL("../src/DashboardPage.tsx", import.meta.url), "utf8");
const layout = await readFile(new URL("../src/AppLayout.tsx", import.meta.url), "utf8");
const i18n = await readFile(new URL("../src/i18n.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(i18n, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const { messages } = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);

test("authentication controls have explicit readable native, focus, and Safari autofill styles", () => {
  assert.match(css, /\.auth-form input[^]*?color:\s*#f1f2eb/);
  assert.match(css, /\.auth-form input::placeholder[^]*?color:\s*#c0c8b8[^]*?opacity:\s*1/);
  assert.match(css, /\.auth-form input\[type="date"\]::-webkit-datetime-edit/);
  assert.match(css, /\.auth-form select option[^]*?background:\s*#242d24/);
  assert.match(css, /\.auth-form input:-webkit-autofill[^]*?-webkit-text-fill-color:\s*#f1f2eb/);
  assert.match(css, /\.auth-form input:focus-visible, \.auth-form select:focus-visible/);
  assert.match(css, /@media \(max-width: 640px\)[^]*?\.auth-form input[^]*?font-size:\s*16px/);
});

test("sign-in and registration fields use translated labels in English, Russian, and Kazakh", () => {
  for (const language of ["en", "ru", "kk"]) {
    for (const key of ["login", "register", "fullName", "email", "password", "dateOfBirth", "phoneNumber", "gender"]) {
      assert.ok(messages[language][key]?.trim(), `${language}.${key} must be translated`);
    }
  }
  for (const field of ["fullName", "email", "password", "dateOfBirth", "phoneNumber", "gender"]) {
    assert.ok(dashboard.includes(`t.${field}`), `authentication form should use t.${field}`);
  }
});

test("other workspace forms keep explicit readable colors and Safari autofill handling", () => {
  assert.match(css, /\.workspace-content input[^]*?color:\s*var\(--ink\)/);
  assert.match(css, /\.workspace-content input::placeholder[^]*?color:\s*#68756a/);
  assert.match(css, /\.workspace-content input:-webkit-autofill[^]*?-webkit-text-fill-color:\s*var\(--ink\)/);
});

test("membership selects stay legible on both plan cards and the account area stays on the topbar row", () => {
  assert.match(css, /\.membership-plan-card \.membership-branch-select select,[^]*?background-color:\s*#fffefa;[^]*?color:\s*#23352b;[^]*?color-scheme:\s*light;[^]*?appearance:\s*none;/);
  assert.match(css, /\.membership-plan-card \.membership-branch-select select option,[^]*?color:\s*#23352b;[^]*?background-color:\s*#fffefa;/);
  assert.match(css, /\.membership-plan-all_branches \.membership-branch-select,[^]*?color:\s*#e4eadb;/);
  assert.match(css, /\.workspace-shell\.authenticated-shell \.workspace-topbar\s*\{[^}]*grid-template-columns:\s*38px auto minmax\(0, 1fr\) max-content/);
  assert.match(css, /\.topbar-account-signout\s*\{[^}]*white-space:\s*nowrap/);
});

test("authenticated topbar keeps role, circular avatar, and sign out together across languages and screen sizes", () => {
  assert.match(layout, /<div className="topbar-account-area">\s*<span className="topbar-role-label">\{roleLabel\(props\.user\.role, props\.t\)\}<\/span>[\s\S]*?<span className="avatar">[\s\S]*?<\/span>[\s\S]*?className="topbar-account-signout"/);
  assert.match(css, /\.topbar-account \.avatar\s*\{[^}]*flex:\s*0 0 36px;[^}]*width:\s*36px;[^}]*height:\s*36px;[^}]*border-radius:\s*50%/);
  assert.match(css, /@media \(max-width: 760px\)[\s\S]*?\.workspace-shell\.authenticated-shell \.topbar-account-area\s*\{[^}]*gap:\s*7px/);
  assert.match(css, /@media \(max-width: 420px\)[\s\S]*?\.workspace-shell\.authenticated-shell \.topbar-role-label/);
  for (const language of ["en", "ru", "kk"]) {
    for (const key of ["roleMember", "roleTrainer", "roleStaff", "roleAdmin", "logout"]) {
      assert.ok(messages[language][key]?.trim(), `${language}.${key} must be translated`);
    }
  }
  assert.match(layout, /if \(role === "admin"\) return t\.roleAdmin/);
  assert.match(layout, /if \(role === "staff"\) return t\.roleStaff/);
  assert.match(layout, /if \(role === "trainer"\) return t\.roleTrainer/);
  assert.match(layout, /return t\.roleMember/);
});
