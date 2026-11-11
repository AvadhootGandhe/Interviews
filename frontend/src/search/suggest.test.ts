import assert from "node:assert/strict";
import { test } from "node:test";
import { MAX_SUGGESTIONS, matchRange, suggest } from "./suggest.ts";

const COMPANIES = [
  "Amazon", "AWS Bedrock", "General (no company)", "GoDaddy", "Google", "Google-Cloud", "Google-DeepMind",
  "Google-Spanner", "GoogleCloud", "Meta", "Microsoft", "Snap", "Bloomberg",
];

test("typing 'goo' lists the Google family, shortest first", () => {
  assert.deepEqual(suggest("goo", COMPANIES), [
    "Google", "GoogleCloud", "Google-Cloud", "Google-Spanner", "Google-DeepMind",
  ]);
});

test("an empty or blank query shows nothing", () => {
  assert.deepEqual(suggest("", COMPANIES), []);
  assert.deepEqual(suggest("   \t", COMPANIES), []);
});

test("case, spaces and punctuation are ignored", () => {
  for (const q of ["google cloud", "google-cloud", "googlecloud", "GOOGLE_CLOUD"]) {
    assert.deepEqual(suggest(q, COMPANIES), ["GoogleCloud", "Google-Cloud"], q);
  }
});

test("ranking: exact, then starts with, then a word starts with, then contains", () => {
  const items = ["Xmeta", "Meta Labs", "Big Meta", "Meta"];
  assert.deepEqual(suggest("meta", items), ["Meta", "Meta Labs", "Big Meta", "Xmeta"]);
});

test("ties go to the shorter item, then alphabetical", () => {
  assert.deepEqual(suggest("s", ["Snowflake", "Snap", "Stripe", "Shopify", "Swiggy"]), ["Snap", "Stripe", "Swiggy", "Shopify", "Snowflake"]);
  assert.deepEqual(suggest("b", ["beta", "Alfa", "Bravo", "alpha"]), ["beta", "Bravo"]);
});

test("'gen' finds the General entry by its label", () => {
  assert.deepEqual(suggest("gen", COMPANIES), ["General (no company)"]);
  assert.deepEqual(suggest("no company", COMPANIES), ["General (no company)"]);
});

test("a word inside the name matches: 'bed' finds AWS Bedrock", () => {
  assert.deepEqual(suggest("bed", COMPANIES), ["AWS Bedrock"]);
});

test("at most 8 by default, or the given limit", () => {
  const many = Array.from({ length: 30 }, (_, i) => `Acme ${i}`);
  assert.equal(suggest("acme", many).length, MAX_SUGGESTIONS);
  assert.equal(MAX_SUGGESTIONS, 8);
  assert.equal(suggest("acme", many, 3).length, 3);
});

test("duplicates appear once", () => {
  assert.deepEqual(suggest("snap", ["Snap", "Snap", "Snapdeal"]), ["Snap", "Snapdeal"]);
});

test("no match gives an empty list", () => {
  assert.deepEqual(suggest("zzzz", COMPANIES), []);
});

test("matchRange marks the matched part of the original text", () => {
  assert.deepEqual(matchRange("goo", "Google-Cloud"), [0, 3]);
  assert.deepEqual(matchRange("google cloud", "Google-Cloud"), [0, 12]);
  assert.deepEqual(matchRange("cloud", "Google-Cloud"), [7, 12]);
  assert.deepEqual(matchRange("bed", "AWS Bedrock"), [4, 7]);
  assert.deepEqual(matchRange("gen", "General (no company)"), [0, 3]);
  assert.equal(matchRange("zzz", "Google"), null);
  assert.equal(matchRange("", "Google"), null);
});

test("matchRange prefers a word start over an earlier inner match", () => {
  // "soft" is inside "Microsoft" but starts the word "Soft" in the second item
  assert.deepEqual(matchRange("soft", "Microsoft"), [5, 9]);
  assert.deepEqual(matchRange("soft", "Hisoft Soft"), [7, 11]);
});
