import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/classTrainerFiltering.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const helper = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);

const trainers = [
  { id: 1, full_name: "Aliya" },
  { id: 2, full_name: "Arman" },
  { id: 3, full_name: "Dana" },
];
const assignments = {
  1: [10, 20],
  2: [20],
  3: [30],
};

test("trainer dropdown options include only trainers assigned to the selected branch", () => {
  assert.deepEqual(helper.trainersForBranch(trainers, 20, assignments), [trainers[0], trainers[1]]);
  assert.deepEqual(helper.trainersForBranch(trainers, 30, assignments), [trainers[2]]);
});

test("no branch or no assignments produces an empty trainer list", () => {
  assert.deepEqual(helper.trainersForBranch(trainers, null, assignments), []);
  assert.deepEqual(helper.trainersForBranch(trainers, 99, assignments), []);
});

test("changing branches keeps a trainer only when the trainer is assigned to the new branch", () => {
  const selected = { trainer_id: 1, trainer: "Aliya" };
  assert.deepEqual(helper.selectionAfterBranchChange(selected, 10, 20, assignments), selected);
  assert.deepEqual(helper.selectionAfterBranchChange(selected, 10, 30, assignments), {
    trainer_id: null,
    trainer: "",
  });
});

test("changing branches clears a legacy trainer name when its branch assignment cannot be verified", () => {
  assert.deepEqual(
    helper.selectionAfterBranchChange({ trainer_id: null, trainer: "Legacy name" }, 10, 20, assignments),
    { trainer_id: null, trainer: "" },
  );
});
