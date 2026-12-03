import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/receiptPricing.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const helper = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);

test("receipt only shows a discount breakdown when it matches the persisted payment", () => {
  const quote = { code: "WELCOME10", original: "2500.00", discount: "250.00", total: "2250.00" };
  assert.deepEqual(helper.receiptAmountsFromPersistedPayment("2250.00", quote), {
    originalAmount: "2500.00",
    discountAmount: "250.00",
  });
  assert.deepEqual(helper.receiptAmountsFromPersistedPayment("2250.01", quote), {
    originalAmount: "2250.01",
  });
  assert.deepEqual(helper.receiptAmountsFromPersistedPayment("3000.00"), {
    originalAmount: "3000.00",
  });
});
