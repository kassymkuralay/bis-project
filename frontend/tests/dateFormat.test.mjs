import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/dateFormat.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const helper = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);

test("class dates and editor inputs use Almaty time regardless of the browser timezone", () => {
  const utc = "2030-01-01T20:00:00Z";
  assert.equal(helper.almatyDateKey(utc), "2030-01-02");
  assert.equal(helper.almatyDateTimeLocal(utc), "2030-01-02T01:00");
  assert.equal(helper.almatyDateTimeToUtcIso("2030-01-02T01:00"), "2030-01-01T20:00:00.000Z");
});

test("localized display uses the same Almaty calendar day in English, Russian, and Kazakh", () => {
  const utc = new Date("2030-01-01T20:00:00Z");
  for (const language of ["en", "ru", "kk"]) {
    const displayed = helper.formatLocalizedDate(utc, language, {
      weekday: "long", month: "long", day: "numeric", year: "numeric",
    });
    assert.match(displayed, /2/);
    assert.doesNotMatch(displayed, /January 1|января 1|қаңтар 1/i);
  }
});
