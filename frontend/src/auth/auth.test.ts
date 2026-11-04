import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import {
  GUEST_KEY, MESSAGES, PASSWORD_MIN, hasErrors, loadGuest, normalizeEmail, saveGuest, validateConfirm, validateCredentials,
  validateEmail, validatePassword,
} from "./auth.ts";

class MemStorage {
  data = new Map<string, string>();
  throwOnSet = false;
  getItem(k: string) { return this.data.has(k) ? this.data.get(k)! : null; }
  setItem(k: string, v: string) { if (this.throwOnSet) throw new Error("full"); this.data.set(k, String(v)); }
  removeItem(k: string) { this.data.delete(k); }
}
let store: MemStorage;
beforeEach(() => {
  store = new MemStorage();
  (globalThis as { sessionStorage?: unknown }).sessionStorage = store;
});

test("validateEmail accepts ordinary addresses, trimming spaces", () => {
  for (const ok of ["a@b.co", "  asha.k+mock@mail.example.com ", "X@Y.IO"]) assert.equal(validateEmail(ok), null);
});

test("validateEmail: empty vs malformed get different messages", () => {
  assert.equal(validateEmail(""), MESSAGES.emailMissing);
  assert.equal(validateEmail("   "), MESSAGES.emailMissing);
  for (const bad of ["asha", "asha@", "@mail.com", "asha@mail", "a b@c.com", "a@b@c.com"]) {
    assert.equal(validateEmail(bad), MESSAGES.emailInvalid, bad);
  }
});

test("validateEmail rejects addresses over 254 characters", () => {
  assert.equal(validateEmail(`${"a".repeat(250)}@b.co`), MESSAGES.emailInvalid);
});

test("normalizeEmail trims and lower-cases", () => {
  assert.equal(normalizeEmail("  Asha@Mail.COM "), "asha@mail.com");
});

test("validatePassword: new passwords need at least 8 characters", () => {
  assert.equal(PASSWORD_MIN, 8);
  assert.equal(validatePassword("", "signup"), MESSAGES.passwordMissing);
  assert.equal(validatePassword("1234567", "signup"), MESSAGES.passwordShort);
  assert.equal(validatePassword("12345678", "signup"), null);
  assert.equal(validatePassword("        ", "signup"), null); // spaces are characters
});

test("validatePassword counts characters, not UTF-16 units", () => {
  assert.equal(validatePassword("🙂🙂🙂🙂", "signup"), MESSAGES.passwordShort);
});

test("validatePassword: signing in only needs something typed", () => {
  assert.equal(validatePassword("", "login"), MESSAGES.passwordMissing);
  assert.equal(validatePassword("short", "login"), null);
});

test("validateCredentials and hasErrors", () => {
  const bad = validateCredentials("nope", "123", "signup");
  assert.deepEqual(bad, { email: MESSAGES.emailInvalid, password: MESSAGES.passwordShort, confirm: MESSAGES.confirmMissing });
  assert.ok(hasErrors(bad));
  assert.ok(!hasErrors(validateCredentials("a@b.co", "123", "login")));
});

test("creating an account needs the password typed twice, exactly the same", () => {
  assert.equal(validateConfirm("correct-horse", ""), MESSAGES.confirmMissing);
  assert.equal(validateConfirm("correct-horse", "correct-hors"), MESSAGES.confirmMismatch);
  assert.equal(validateConfirm("correct-horse", "Correct-horse"), MESSAGES.confirmMismatch); // case matters
  assert.equal(validateConfirm("correct-horse ", "correct-horse"), MESSAGES.confirmMismatch); // spaces count
  assert.equal(validateConfirm("correct-horse", "correct-horse"), null);
  assert.ok(!hasErrors(validateCredentials("a@b.co", "correct-horse", "signup", "correct-horse")));
  assert.ok(hasErrors(validateCredentials("a@b.co", "correct-horse", "signup", "correct-hose")));
});

test("signing in never asks for a second password", () => {
  assert.equal(validateCredentials("a@b.co", "x", "login").confirm, null);
  assert.equal(validateCredentials("a@b.co", "x", "login", "different").confirm, null);
});

test("guest choice is remembered for the tab and can be cleared", () => {
  assert.equal(loadGuest(), false);
  saveGuest(true);
  assert.equal(store.getItem(GUEST_KEY), "1");
  assert.equal(loadGuest(), true);
  saveGuest(false);
  assert.equal(loadGuest(), false);
});

test("guest helpers survive blocked storage", () => {
  store.throwOnSet = true;
  assert.doesNotThrow(() => saveGuest(true));
  (globalThis as { sessionStorage?: unknown }).sessionStorage = undefined;
  assert.equal(loadGuest(), false);
});
