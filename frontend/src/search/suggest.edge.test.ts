import assert from "node:assert/strict";
import { test } from "node:test";
import { matchRange, suggest } from "./suggest.ts";

test("accents are ignored both ways", () => {
  assert.deepEqual(suggest("nestle", ["Nestlé", "Nest"]), ["Nestlé"]);
  assert.deepEqual(suggest("NESTLÉ", ["Nestlé", "Nestle SA"]), ["Nestlé", "Nestle SA"]);
  assert.deepEqual(matchRange("nestle", "Nestlé"), [0, 6]);
});

test("decomposed accents in the item still map back to the right range", () => {
  const item = "Néstle"; // é written as e + combining accent
  assert.deepEqual(suggest("nest", [item]), [item]);
  assert.deepEqual(matchRange("nest", item), [0, 5]);
});

test("regex-special characters are plain text", () => {
  assert.deepEqual(suggest("c++", ["C++", "Cisco", "Acme"]), ["C++", "Cisco", "Acme"]);
  assert.deepEqual(suggest("a.b", ["AB Corp", "a.b", "Axb"]), ["a.b", "AB Corp"]);
  for (const q of ["(", "[", "*", "\\", "$^", ".*", "?"]) {
    assert.deepEqual(suggest(q, ["Google", "(Paren)", "a*b"]), [], q);
  }
});

test("punctuation-only queries show nothing", () => {
  assert.deepEqual(suggest("---", ["Google-Cloud"]), []);
  assert.equal(matchRange("---", "Google-Cloud"), null);
});

test("a very long query is safe and quick", () => {
  const items = Array.from({ length: 1500 }, (_, i) => `Company ${i}`);
  const t = performance.now();
  assert.deepEqual(suggest("x".repeat(100_000), items), []);
  assert.deepEqual(suggest("company ".repeat(5000), items), []);
  assert.ok(performance.now() - t < 500);
});

test("1,500 items with a common query stays fast", () => {
  const items = Array.from({ length: 1500 }, (_, i) => `Company-${i} Labs (${i % 7})`);
  const t = performance.now();
  for (let i = 0; i < 20; i++) suggest("co", items);
  assert.ok(performance.now() - t < 1000);
  assert.equal(suggest("co", items).length, 8);
});

test("odd limits", () => {
  assert.deepEqual(suggest("g", ["Google"], 0), []);
  assert.deepEqual(suggest("g", ["Google"], -3), []);
  assert.deepEqual(suggest("g", ["Google"], Number.NaN), []);
  assert.deepEqual(suggest("g", ["Google", "GoDaddy"], 1.7), ["Google"]);
});

test("empty items and empty strings in items", () => {
  assert.deepEqual(suggest("g", []), []);
  assert.deepEqual(suggest("g", ["", " ", "-", "G"]), ["G"]);
});

test("items that differ only in case are both kept, in a stable order", () => {
  assert.deepEqual(suggest("ab", ["abc", "ABC"]), ["ABC", "abc"]);
  assert.deepEqual(suggest("ab", ["ABC", "abc"]), ["ABC", "abc"]);
});

test("surrounding spaces in the query are ignored", () => {
  assert.deepEqual(suggest("  meta  ", ["Meta", "Metaverse"]), ["Meta", "Metaverse"]);
});

test("non-Latin scripts and emoji", () => {
  assert.deepEqual(suggest("東京", ["東京ガス", "大阪"]), ["東京ガス"]);
  assert.deepEqual(matchRange("東京", "東京ガス"), [0, 2]);
  assert.deepEqual(suggest("rocket", ["🚀 Rocket Labs", "Rockstar"]), ["🚀 Rocket Labs"]);
  assert.deepEqual(matchRange("rocket", "🚀 Rocket Labs"), [3, 9]);
});

test("word boundaries: space, dash, underscore, dot, bracket and slash", () => {
  const items = ["xx yy", "xx-yy", "xx_yy", "xx.yy", "xx(yy", "xx/yy", "xxyy"];
  assert.deepEqual(matchRange("yy", "xx(yy"), [3, 5]);
  // all of the boundary ones are word-start matches, ahead of plain "contains"
  assert.equal(suggest("yy", items).at(-1), "xxyy");
});

test("matchRange covers the full original span, punctuation inside included", () => {
  assert.deepEqual(matchRange("googlecloud", "Google - Cloud"), [0, 14]);
  assert.deepEqual(matchRange("c++", "C++"), [0, 1]);
});
