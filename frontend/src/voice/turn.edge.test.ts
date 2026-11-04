import assert from "node:assert/strict";
import { test } from "node:test";
import { applyResult, countdownSeconds, emptyTurn, fullText, joinText, shouldSend, silenceLeftMs } from "./turn.ts";

test("joinText trims and skips empty sides", () => {
  assert.equal(joinText("", ""), "");
  assert.equal(joinText("  a ", ""), "a");
  assert.equal(joinText("", " b"), "b");
  assert.equal(joinText(" a ", " b "), "a b");
});

test("nothing said: never sends, no countdown", () => {
  const s = emptyTurn();
  assert.equal(silenceLeftMs(s, 1e9, 1500), null);
  assert.equal(shouldSend(s, 1e9, 1500), false);
  assert.equal(countdownSeconds(s, 1e9, 1500), null);
});

test("whitespace-only results are silence and do not reset the timer", () => {
  let s = applyResult(emptyTurn(), "hello", false, 100);
  s = applyResult(s, "   ", false, 900);
  assert.equal(s.lastSpeechAt, 100);
  assert.equal(s.interimText, "hello");
});

test("empty final clears a stale interim but keeps final text", () => {
  let s = applyResult(emptyTurn(), "I led", true, 0);
  s = applyResult(s, "the team", false, 10);
  s = applyResult(s, "", true, 20);
  assert.equal(s.interimText, "");
  assert.equal(fullText(s), "I led");
});

test("empty final with nothing said keeps the turn empty", () => {
  const s = applyResult(emptyTurn(), "", true, 50);
  assert.equal(s.lastSpeechAt, null);
  assert.equal(shouldSend(s, 10_000, 1500), false);
});

test("interim replaces interim; final appends", () => {
  let s = applyResult(emptyTurn(), "I", false, 0);
  s = applyResult(s, "I think", false, 1);
  assert.equal(fullText(s), "I think");
  s = applyResult(s, "I think so.", true, 2);
  s = applyResult(s, "Then", false, 3);
  assert.equal(fullText(s), "I think so. Then");
});

test("sends exactly at the silence boundary, not 1 ms before", () => {
  const s = applyResult(emptyTurn(), "done", true, 1000);
  assert.equal(shouldSend(s, 2499, 1500), false);
  assert.equal(shouldSend(s, 2500, 1500), true);
});

test("clock going backwards never yields negative wait or early send", () => {
  const s = applyResult(emptyTurn(), "hi", true, 1000);
  const left = silenceLeftMs(s, 500, 1500)!;
  assert.ok(left >= 1500);
  assert.equal(shouldSend(s, 500, 1500), false);
});

test("zero silence window sends immediately after speech", () => {
  const s = applyResult(emptyTurn(), "hi", true, 1000);
  assert.equal(shouldSend(s, 1000, 0), true);
});

test("countdown: hidden before showAfter, shown after, gone at zero", () => {
  const s = applyResult(emptyTurn(), "hi", true, 0);
  assert.equal(countdownSeconds(s, 699, 3000), null);
  assert.equal(countdownSeconds(s, 700, 3000), 3);
  assert.equal(countdownSeconds(s, 2001, 3000), 1);
  assert.equal(countdownSeconds(s, 3000, 3000), null);
});

test("silence window shorter than showAfter never shows a countdown", () => {
  const s = applyResult(emptyTurn(), "hi", true, 0);
  for (let t = 0; t <= 600; t += 50) assert.equal(countdownSeconds(s, t, 600), null);
});

test("applyResult does not mutate the input state", () => {
  const s = emptyTurn();
  const frozen = Object.freeze({ ...s });
  applyResult(frozen, "x", true, 1);
  applyResult(frozen, "x", false, 1);
  assert.deepEqual(frozen, emptyTurn());
});
