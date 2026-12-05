import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const css = await readFile(new URL("../src/styles.css", import.meta.url), "utf8");
const dashboard = await readFile(new URL("../src/DashboardPage.tsx", import.meta.url), "utf8");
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
