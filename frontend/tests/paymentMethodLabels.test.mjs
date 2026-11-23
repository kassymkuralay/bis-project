import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

async function loadTs(relativePath) {
  const source = await readFile(new URL(relativePath, import.meta.url), "utf8");
  const code = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  return import(`data:text/javascript;base64,${Buffer.from(code).toString("base64")}`);
}

const [{ demoPaymentMethodLabel, savedPaymentMethodLabel, isVisaPaymentMethod }, { messages }] = await Promise.all([
  loadTs("../src/paymentMethodLabels.ts"),
  loadTs("../src/i18n.ts"),
]);

test("payment brands use the selected English, Russian, and Kazakh labels", () => {
  for (const language of ["en", "ru", "kk"]) {
    assert.equal(demoPaymentMethodLabel("Visa (Demo)", messages[language]), messages[language].visaDemo);
    assert.equal(demoPaymentMethodLabel("Mastercard (Demo)", messages[language]), messages[language].mastercardDemo);
    assert.equal(demoPaymentMethodLabel("Kaspi (Demo)", messages[language]), messages[language].kaspiDemo);
  }
});

test("saved Visa methods show only a masked last-four label", () => {
  assert.equal(savedPaymentMethodLabel("Visa", "4242", messages.en), "Visa •••• 4242");
  assert.equal(savedPaymentMethodLabel("Visa", null, messages.en), "Visa");
});

test("only Visa saved methods are eligible for new checkout choices", () => {
  assert.equal(isVisaPaymentMethod({ brand: "Visa" }), true);
  assert.equal(isVisaPaymentMethod({ brand: "Visa (Demo)" }), true);
  assert.equal(isVisaPaymentMethod({ brand: "Mastercard (Demo)" }), false);
  assert.equal(isVisaPaymentMethod({ brand: "Kaspi (Demo)" }), false);
});

test("legacy or unknown methods stay readable", () => {
  assert.equal(demoPaymentMethodLabel("Cash", messages.en), "Cash");
  assert.equal(demoPaymentMethodLabel(null, messages.en), messages.en.paymentCard);
});
