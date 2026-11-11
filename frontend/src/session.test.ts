import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { clearSession, loadSession, newId, saveSession, type SavedSession } from "./session.ts";

const KEY = "interview.session";

function memoryStorage(seed: Record<string, string> = {}) {
  const data = new Map(Object.entries(seed));
  return {
    getItem: (k: string) => (data.has(k) ? data.get(k)! : null),
    setItem: (k: string, v: string) => void data.set(k, String(v)),
    removeItem: (k: string) => void data.delete(k),
    data,
  };
}
const throwing = {
  getItem: () => { throw new Error("SecurityError"); },
  setItem: () => { throw new Error("QuotaExceededError"); },
  removeItem: () => { throw new Error("SecurityError"); },
};
const setStorage = (s: unknown) => Object.defineProperty(globalThis, "sessionStorage", { value: s, configurable: true, writable: true });
afterEach(() => { delete (globalThis as { sessionStorage?: unknown }).sessionStorage; });

const sample: SavedSession = {
  sessionId: "s1", name: "Asha", company: "General", role: "Backend", roleTitle: "Backend Engineer", level: "SDE-1",
  mode: "behavioral", voice: false, voiceOn: false, endsAt: 1_800_000_000, done: false, finalSeen: false, view: "interview",
  messages: [{ id: "1", role: "interviewer", text: "Tell me about yourself — 🙂 \"quotes\" \n newline" }],
};

test("missing session returns null", () => {
  setStorage(memoryStorage());
  assert.equal(loadSession(), null);
});

test("empty string returns null", () => {
  setStorage(memoryStorage({ [KEY]: "" }));
  assert.equal(loadSession(), null);
});

test("corrupt JSON returns null instead of throwing", () => {
  for (const bad of ["{", "undefined", "{'a':1}", "[1,2", "\u0000"]) {
    setStorage(memoryStorage({ [KEY]: bad }));
    assert.equal(loadSession(), null, bad);
  }
});

test("JSON 'null' returns null", () => {
  setStorage(memoryStorage({ [KEY]: "null" }));
  assert.equal(loadSession(), null);
});

test("valid JSON of the wrong shape is rejected", () => {
  for (const wrong of ["42", "[]", "{}", "\"text\"", "true", '{"sessionId":"s1"}', '{"sessionId":1,"messages":[]}', '{"sessionId":"s1","messages":{}}']) {
    setStorage(memoryStorage({ [KEY]: wrong }));
    assert.equal(loadSession(), null, wrong);
  }
});

test("save then load round-trips unicode, quotes and newlines", () => {
  setStorage(memoryStorage());
  saveSession(sample);
  assert.deepEqual(loadSession(), sample);
});

test("clear removes the saved session", () => {
  const store = memoryStorage();
  setStorage(store);
  saveSession(sample);
  clearSession();
  assert.equal(store.data.has(KEY), false);
  assert.equal(loadSession(), null);
});

test("blocked or full storage never throws", () => {
  setStorage(throwing);
  assert.equal(loadSession(), null);
  assert.doesNotThrow(() => saveSession(sample));
  assert.doesNotThrow(() => clearSession());
});

test("no sessionStorage at all (non-browser) never throws", () => {
  assert.equal(loadSession(), null);
  assert.doesNotThrow(() => saveSession(sample));
  assert.doesNotThrow(() => clearSession());
});

test("newId is unique even within the same millisecond", () => {
  const ids = new Set(Array.from({ length: 1000 }, newId));
  assert.equal(ids.size, 1000);
});

test("an older saved session without warnings or endReason still loads", () => {
  setStorage(memoryStorage({ [KEY]: JSON.stringify(sample) }));
  const s = loadSession();
  assert.ok(s);
  assert.equal(s.warnings, undefined);
  assert.equal(s.endReason, undefined);
  assert.deepEqual(s.messages, sample.messages);
});

test("warnings and endReason round-trip", () => {
  setStorage(memoryStorage());
  const ended: SavedSession = { ...sample, done: true, warnings: 2, endReason: "conduct" };
  saveSession(ended);
  assert.deepEqual(loadSession(), ended);
});
