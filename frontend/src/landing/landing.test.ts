import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { LANDED_KEY, loadLanded, saveLanded } from "./landing.ts";

class MemStorage {
  data = new Map<string, string>();
  throwOnGet = false;
  throwOnSet = false;
  getItem(k: string) { if (this.throwOnGet) throw new Error("blocked"); return this.data.has(k) ? this.data.get(k)! : null; }
  setItem(k: string, v: string) { if (this.throwOnSet) throw new Error("full"); this.data.set(k, String(v)); }
  removeItem(k: string) { this.data.delete(k); }
}
let store: MemStorage;
beforeEach(() => {
  store = new MemStorage();
  (globalThis as { sessionStorage?: unknown }).sessionStorage = store;
});

test("a fresh tab has not landed", () => {
  assert.equal(loadLanded(), false);
});

test("saveLanded is remembered for the tab", () => {
  saveLanded();
  assert.equal(store.data.get(LANDED_KEY), "1");
  assert.equal(loadLanded(), true);
});

test("only the exact value counts", () => {
  store.data.set(LANDED_KEY, "true");
  assert.equal(loadLanded(), false);
});

test("blocked storage never throws", () => {
  store.throwOnSet = true;
  assert.doesNotThrow(saveLanded);
  store.throwOnGet = true;
  assert.equal(loadLanded(), false);
});

test("no storage at all never throws", () => {
  delete (globalThis as { sessionStorage?: unknown }).sessionStorage;
  assert.doesNotThrow(saveLanded);
  assert.equal(loadLanded(), false);
});
