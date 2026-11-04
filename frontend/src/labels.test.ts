import assert from "node:assert/strict";
import { test } from "node:test";
import { GENERAL, INTERVIEWER, companyLabel, companyShort, levelLabel } from "./labels.ts";

test("General gets a friendly label; real companies pass through", () => {
  assert.equal(companyLabel(GENERAL), "General (no company)");
  assert.equal(companyShort(GENERAL), "No specific company");
  assert.equal(companyLabel("Amazon"), "Amazon");
  assert.equal(companyShort("AWS Bedrock"), "AWS Bedrock");
});

test("General match is exact (case and spaces matter)", () => {
  assert.equal(companyLabel("general"), "general");
  assert.equal(companyLabel(" General"), " General");
  assert.equal(companyLabel(""), "");
});

test("levels: Senior is expanded, others and unknowns pass through", () => {
  assert.equal(levelLabel("Senior"), "Senior (SDE-3+)");
  assert.equal(levelLabel("Fresher"), "Fresher");
  assert.equal(levelLabel("SDE-2"), "SDE-2");
  assert.equal(levelLabel("Principal"), "Principal");
  assert.equal(levelLabel(""), "");
});

test("prototype keys are not treated as levels", { todo: "BUG: labels.ts:12 LEVEL_LABEL is a plain object, so levelLabel(\"toString\") returns Object.prototype.toString (a function), not the string" }, () => {
  assert.equal(levelLabel("toString"), "toString");
  assert.equal(levelLabel("constructor"), "constructor");
  assert.equal(levelLabel("__proto__"), "__proto__");
});

test("the interviewer is Alex", () => {
  assert.equal(INTERVIEWER, "Alex");
});
