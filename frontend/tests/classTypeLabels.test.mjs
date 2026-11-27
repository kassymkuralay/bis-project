import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/classTypeLabels.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const helper = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);

test("class type options deduplicate values that differ only by case", () => {
  assert.deepEqual(
    helper.uniqueClassTypeLabels(["yoga", "Yoga", "Pilates", "pilates", " Strength Training "]),
    ["Pilates", "Strength Training", "Yoga"],
  );
});

test("class type options ignore blank and missing values while keeping distinct labels", () => {
  assert.deepEqual(helper.uniqueClassTypeLabels([null, undefined, "", "  ", "Cardio", "HIIT"]), ["Cardio", "HIIT"]);
});
