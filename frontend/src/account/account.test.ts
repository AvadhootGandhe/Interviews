import assert from "node:assert/strict";
import { test } from "node:test";
import { displayName, initialsFor } from "./account.ts";

test("initials come from the first and last name", () => {
  assert.equal(initialsFor("Asha Rao"), "AR");
  assert.equal(initialsFor("  asha   kumari  rao "), "AR");
  assert.equal(initialsFor("Asha"), "A");
});

test("the name wins over the email", () => {
  assert.equal(initialsFor("Asha Rao", "zed@example.com"), "AR");
});

test("without a name, initials come from the email before the @", () => {
  assert.equal(initialsFor("", "asha.rao@example.com"), "AR");
  assert.equal(initialsFor(null, "asha@example.com"), "A");
  assert.equal(initialsFor(undefined, "b-x7k2@example.com"), "BX");
});

test("digits and symbols are skipped; accents stay whole", () => {
  assert.equal(initialsFor("", "123@example.com"), "");
  assert.equal(initialsFor("Émile Zola"), "ÉZ");
  assert.equal(initialsFor("42 Ada"), "A");
});

test("nothing usable gives an empty string (the circle shows a person icon)", () => {
  assert.equal(initialsFor(), "");
  assert.equal(initialsFor("   ", "   "), "");
});

test("displayName falls back to a neutral heading", () => {
  assert.equal(displayName("  Asha Rao "), "Asha Rao");
  assert.equal(displayName(""), "Your profile");
  assert.equal(displayName(undefined), "Your profile");
});
