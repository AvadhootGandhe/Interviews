import assert from "node:assert/strict";
import { test } from "node:test";
import { applyResult, countdownSeconds, emptyTurn, fullText, joinText, shouldSend, silenceLeftMs } from "./turn.ts";

const SILENCE = 2500;

test("nothing said means nothing to send and no countdown", () => {
  const s = emptyTurn();
  assert.equal(silenceLeftMs(s, 10_000, SILENCE), null);
  assert.equal(shouldSend(s, 10_000, SILENCE), false);
  assert.equal(countdownSeconds(s, 10_000, SILENCE), null);
});

test("empty results are silence: they never start the clock", () => {
  let s = applyResult(emptyTurn(), "", true, 1000);
  s = applyResult(s, "   ", false, 1200);
  assert.equal(s.lastSpeechAt, null);
  assert.equal(shouldSend(s, 99_999, SILENCE), false);
});

test("interim words show live, then the final result replaces them", () => {
  let s = applyResult(emptyTurn(), "I built a", false, 1000);
  assert.equal(fullText(s), "I built a");
  s = applyResult(s, "I built a cache for our portal.", true, 1500);
  assert.equal(s.interimText, "");
  assert.equal(fullText(s), "I built a cache for our portal.");
});

test("finals accumulate across pauses within one answer", () => {
  let s = applyResult(emptyTurn(), "First I designed it.", true, 1000);
  s = applyResult(s, "Then I tested it.", true, 5000);
  assert.equal(fullText(s), "First I designed it. Then I tested it.");
});

test("sends only after the full silence window", () => {
  const s = applyResult(emptyTurn(), "That is my answer.", true, 10_000);
  assert.equal(shouldSend(s, 10_000 + SILENCE - 1, SILENCE), false);
  assert.equal(shouldSend(s, 10_000 + SILENCE, SILENCE), true);
});

test("speaking again cancels the countdown", () => {
  let s = applyResult(emptyTurn(), "Part one.", true, 10_000);
  assert.equal(countdownSeconds(s, 12_000, SILENCE), 1);
  s = applyResult(s, "and also", false, 12_200);
  assert.equal(shouldSend(s, 12_600, SILENCE), false);
  assert.equal(countdownSeconds(s, 12_600, SILENCE), null);
});

test("countdown stays hidden for short pauses, then counts down in whole seconds", () => {
  const s = applyResult(emptyTurn(), "Done talking.", true, 0);
  assert.equal(countdownSeconds(s, 500, SILENCE), null);
  assert.equal(countdownSeconds(s, 800, SILENCE), 2);
  assert.equal(countdownSeconds(s, 1600, SILENCE), 1);
  assert.equal(countdownSeconds(s, SILENCE, SILENCE), null);
});

test("joinText tidies whitespace", () => {
  assert.equal(joinText(" a ", " b "), "a b");
  assert.equal(joinText("", "b"), "b");
  assert.equal(joinText("a", ""), "a");
});
