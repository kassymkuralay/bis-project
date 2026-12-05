import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

async function loadTypeScript(url) {
  const source = await readFile(url, "utf8");
  const compiled = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  return import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);
}

const { messages } = await loadTypeScript(new URL("../src/i18n.ts", import.meta.url));
const labels = await loadTypeScript(new URL("../src/classLabels.ts", import.meta.url));

test("known difficulty codes are localized and custom values are preserved", () => {
  assert.equal(labels.localizedDifficulty("low", messages.en), "Low");
  assert.equal(labels.localizedDifficulty("MEDIUM", messages.ru), "Средняя");
  assert.equal(labels.localizedDifficulty(" hard ", messages.kk), "Қиын");
  assert.equal(labels.localizedDifficulty("Beginner friendly", messages.ru), "Beginner friendly");
  assert.equal(labels.localizedDifficulty(null, messages.en), "");
});

test("class counts use correct Russian forms and natural English and Kazakh labels", () => {
  assert.equal(labels.formatClassCount(1, "ru", messages.ru), "1 занятие");
  assert.equal(labels.formatClassCount(2, "ru", messages.ru), "2 занятия");
  assert.equal(labels.formatClassCount(5, "ru", messages.ru), "5 занятий");
  assert.equal(labels.formatClassCount(21, "ru", messages.ru), "21 занятие");
  assert.equal(labels.formatClassCount(1, "en", messages.en), "1 class");
  assert.equal(labels.formatClassCount(3, "en", messages.en), "3 classes");
  assert.equal(labels.formatClassCount(27, "kk", messages.kk), "27 сабақ");
});

test("search labels exist consistently in all three supported languages", () => {
  for (const key of ["catalogSearchPlaceholder", "catalogSearchPrompt", "catalogSearchLoading", "catalogSearchEmpty", "catalogSearchError", "catalogSearchRetry", "catalogSearchClasses", "catalogSearchTrainers", "catalogSearchBranches", "catalogSearchResults"]) {
    assert.ok(messages.en[key], `English ${key}`);
    assert.ok(messages.ru[key], `Russian ${key}`);
    assert.ok(messages.kk[key], `Kazakh ${key}`);
  }
});

test("guest pass booking and admin history labels exist in all supported languages", () => {
  for (const key of [
    "guestPassActiveMembershipRequired", "guestPassSelfRedeem", "guestPassAlreadyBooked",
    "guestPassBookingOption", "guestPassZeroPriceNotice", "guestPassApply", "guestPassApplied",
    "guestPassOriginalPrice", "guestPassFinalPrice", "guestPassConfirmBooking",
    "guestPassBookingSuccess", "guestPassAdminIntro", "guestPassIssuer", "guestPassRecipient",
    "guestPassBooking", "guestPassNotRedeemed", "guestPassAdminEmpty",
  ]) {
    assert.ok(messages.en[key], `English ${key}`);
    assert.ok(messages.ru[key], `Russian ${key}`);
    assert.ok(messages.kk[key], `Kazakh ${key}`);
  }
});
