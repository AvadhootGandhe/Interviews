import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import {
  DEGREES, KINDS, LIMITS, PROFILE_KEY, STEP_COPY, clearProfile, isOptional, loadProfile, reviewRows, sanitizeProfile, saveProfile,
  stepsFor, suggestLevel, summaryLine, toStartProfile, validate, type Profile, type StepId,
} from "./profile.ts";

// A tiny in-memory sessionStorage.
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

const LEVELS = ["Fresher", "SDE-1", "SDE-2", "Senior"];

// ---------- stepsFor / isOptional ----------

test("before a kind: only name and kind", () => {
  assert.deepEqual(stepsFor({}), ["name", "kind"]);
  assert.deepEqual(stepsFor({ name: "Asha" }), ["name", "kind"]);
});

test("student path", () => {
  assert.deepEqual(stepsFor({ kind: "student" }), ["name", "kind", "degree", "year", "cgpa", "internships", "interests", "goal"]);
});

test("professional path", () => {
  assert.deepEqual(stepsFor({ kind: "professional" }), [
    "name", "kind", "currentRole", "experience", "company", "skills", "led", "targetRole",
  ]);
});

test("switching kind drops the other path's steps (answers of the other path do not add steps)", () => {
  const p: Profile = { kind: "professional", degree: "btech", year: "final" };
  assert.ok(!stepsFor(p).includes("degree"));
});

test("every step has copy, and only kind is required", () => {
  const all = new Set<StepId>([...stepsFor({ kind: "student" }), ...stepsFor({ kind: "professional" })]);
  for (const s of all) {
    assert.ok(STEP_COPY[s].title.length > 0);
    assert.equal(isOptional(s), s !== "kind");
  }
});

// ---------- validate ----------

test("empty answers are fine on every step", () => {
  for (const s of stepsFor({ kind: "student" }).concat(stepsFor({ kind: "professional" }))) {
    assert.equal(validate(s, {}), null, s);
  }
});

test("CGPA on the 10 scale: edges", () => {
  for (const ok of ["0", "10", "8.75", " 9.1 ", "10.0"]) assert.equal(validate("cgpa", { cgpa: ok }), null, ok);
  for (const bad of ["10.01", "11", "-1", "abc", "8,5", "1e1", ".5", "5.", "NaN", "Infinity"]) {
    assert.match(validate("cgpa", { cgpa: bad }) ?? "", /0 to 10/, bad);
  }
});

test("CGPA on the 4 scale", () => {
  assert.equal(validate("cgpa", { cgpa: "4", cgpaScale: 4 }), null);
  assert.equal(validate("cgpa", { cgpa: "3.9", cgpaScale: 4 }), null);
  assert.match(validate("cgpa", { cgpa: "4.01", cgpaScale: 4 }) ?? "", /0 to 4/);
  assert.match(validate("cgpa", { cgpa: "8", cgpaScale: 4 }) ?? "", /0 to 4/);
});

test("text caps: at the limit is fine, one over is an error", () => {
  const at = "a".repeat(LIMITS.text);
  const over = "a".repeat(LIMITS.text + 1);
  assert.equal(validate("currentRole", { currentRole: at }), null);
  assert.ok(validate("currentRole", { currentRole: over }));
  assert.ok(validate("company", { company: over }));
  assert.ok(validate("targetRole", { targetRole: over }));
  assert.ok(validate("degree", { major: over }));
  assert.ok(validate("degree", { degree: "other", degreeOther: over }));
  assert.equal(validate("degree", { degree: "btech", degreeOther: over }), null, "other text ignored unless Other");
  assert.equal(validate("name", { name: "a".repeat(LIMITS.name) }), null);
  assert.ok(validate("name", { name: "a".repeat(LIMITS.name + 1) }));
  assert.equal(validate("internships", { internshipNote: "a".repeat(LIMITS.internshipNote) }), null);
  assert.ok(validate("internships", { internshipNote: "a".repeat(LIMITS.internshipNote + 1) }));
});

test("whitespace is collapsed before length checks", () => {
  assert.equal(validate("company", { company: `  ${"a".repeat(LIMITS.text)}   ` }), null);
});

test("chip caps", () => {
  const five = ["a", "b", "c", "d", "e"];
  assert.equal(validate("interests", { interests: five }), null);
  assert.ok(validate("interests", { interests: [...five, "f"] }));
  const eight = ["1", "2", "3", "4", "5", "6", "7", "8"];
  assert.equal(validate("skills", { skills: eight }), null);
  assert.ok(validate("skills", { skills: [...eight, "9"] }));
});

// ---------- suggestLevel ----------

test("level for students and every experience bucket", () => {
  assert.equal(suggestLevel({ kind: "student" }, LEVELS), "Fresher");
  assert.equal(suggestLevel({ kind: "professional", experience: "lt1" }, LEVELS), "Fresher");
  assert.equal(suggestLevel({ kind: "professional", experience: "1_3" }, LEVELS), "SDE-1");
  assert.equal(suggestLevel({ kind: "professional", experience: "3_5" }, LEVELS), "SDE-2");
  assert.equal(suggestLevel({ kind: "professional", experience: "5_8" }, LEVELS), "Senior");
  assert.equal(suggestLevel({ kind: "professional", experience: "8_plus" }, LEVELS), "Senior");
});

test("no level without a basis or when the role lacks it", () => {
  assert.equal(suggestLevel(null, LEVELS), null);
  assert.equal(suggestLevel({}, LEVELS), null);
  assert.equal(suggestLevel({ kind: "professional" }, LEVELS), null);
  assert.equal(suggestLevel({ kind: "student" }, ["SDE-1", "SDE-2"]), null);
  assert.equal(suggestLevel({ kind: "professional", experience: "8_plus" }, []), null);
  assert.equal(suggestLevel({ kind: "professional", experience: "bogus" as never }, LEVELS), null);
});

// ---------- summaryLine / reviewRows ----------

test("summary lines", () => {
  assert.equal(summaryLine({ kind: "student", degree: "btech", year: "final" }), "Student · B.Tech / B.E., Final year");
  assert.equal(summaryLine({ kind: "student" }), "Student");
  assert.equal(summaryLine({ kind: "student", degree: "other", degreeOther: " B.Des " }), "Student · B.Des");
  assert.equal(summaryLine({ kind: "student", degree: "other" }), "Student · Other");
  assert.equal(summaryLine({ kind: "professional", currentRole: "Backend Engineer", experience: "3_5" }),
    "Working professional · Backend Engineer, 3–5 years");
  assert.equal(summaryLine({ kind: "professional" }), "Working professional");
  assert.equal(summaryLine({ name: " Asha " }), "Asha");
  assert.equal(summaryLine({}), "");
});

test("review rows follow step order and skip blanks", () => {
  const rows = reviewRows({
    name: "Asha", kind: "student", degree: "btech", major: "CS", cgpa: "8.5", cgpaScale: 10,
    internships: "one", internshipNote: "Payments team", interests: ["Backend", "backend", "Data"], goal: "both",
  });
  assert.deepEqual(rows.map((r) => r.step), ["name", "kind", "degree", "cgpa", "internships", "interests", "goal"]);
  assert.equal(rows.find((r) => r.step === "degree")!.value, "B.Tech / B.E., CS");
  assert.equal(rows.find((r) => r.step === "cgpa")!.value, "8.5 out of 10");
  assert.equal(rows.find((r) => r.step === "internships")!.value, "One · Payments team");
  assert.equal(rows.find((r) => r.step === "interests")!.value, "Backend, Data");
});

test("internship note hidden when internships is none", () => {
  const rows = reviewRows({ kind: "student", internships: "none", internshipNote: "old note" });
  assert.equal(rows.find((r) => r.step === "internships")!.value, "None yet");
});

test("review rows of the other path are not shown", () => {
  const rows = reviewRows({ kind: "professional", degree: "btech", currentRole: "SRE" });
  assert.deepEqual(rows.map((r) => r.step), ["kind", "currentRole"]);
});

// ---------- toStartProfile ----------

test("null without a kind", () => {
  assert.equal(toStartProfile({}), null);
  assert.equal(toStartProfile({ name: "Asha" }), null);
  assert.equal(toStartProfile({ kind: "alien" as never }), null);
});

test("student: trims, labels the degree, never sends CGPA", () => {
  const out = toStartProfile({
    name: "  Asha  Rao ", kind: "student", degree: "btech", major: " Computer Science ", year: "final",
    cgpa: "9.2", cgpaScale: 10, internships: "two_plus", internshipNote: " Payments ", interests: ["Backend", " ", "Data"],
    goal: "full_time", currentRole: "should drop", skills: ["Java"],
  });
  assert.deepEqual(out, {
    kind: "student", name: "Asha Rao", degree: "B.Tech / B.E.", major: "Computer Science", year: "final",
    internships: "two_plus", internship_note: "Payments", interests: ["Backend", "Data"], goal: "full_time",
  });
  assert.ok(!JSON.stringify(out).includes("9.2"));
  assert.ok(!("cgpa" in (out as object)));
});

test("student: 'other' degree uses the typed text, empty falls back to Other", () => {
  assert.equal(toStartProfile({ kind: "student", degree: "other", degreeOther: "B.Des" })!.degree, "B.Des");
  assert.equal(toStartProfile({ kind: "student", degree: "other" })!.degree, "Other");
});

test("student: no internship note when none", () => {
  const out = toStartProfile({ kind: "student", internships: "none", internshipNote: "x" })!;
  assert.equal(out.internships, "none");
  assert.ok(!("internship_note" in out));
});

test("professional: drops student fields and empties", () => {
  const out = toStartProfile({
    kind: "professional", currentRole: " SRE ", experience: "5_8", company: "   ", skills: ["Go", "go", "AWS"],
    led: "people", targetRole: "", degree: "btech", year: "1", interests: ["Data"], cgpa: "3.9",
  });
  assert.deepEqual(out, { kind: "professional", current_role: "SRE", experience: "5_8", skills: ["Go", "AWS"], led: "people" });
});

test("bad enum values and over-long text are dropped or capped", () => {
  const out = toStartProfile({
    kind: "professional", experience: "forever" as never, led: "kings" as never,
    currentRole: "x".repeat(200), skills: Array.from({ length: 20 }, (_, i) => `s${i}`),
  })!;
  assert.ok(!("experience" in out) && !("led" in out));
  assert.equal(out.current_role!.length, LIMITS.text);
  assert.equal(out.skills!.length, LIMITS.skills);
});

test("only kind gives a minimal profile", () => {
  assert.deepEqual(toStartProfile({ kind: "student" }), { kind: "student" });
});

// ---------- storage ----------

test("save and load round trip", () => {
  const profile: Profile = { name: "Asha", kind: "student", degree: "bca", interests: ["Data"], cgpaScale: 4, cgpa: "3.5" };
  saveProfile({ status: "done", profile });
  assert.deepEqual(loadProfile(), { status: "done", profile });
  saveProfile({ status: "skipped" });
  assert.deepEqual(loadProfile(), { status: "skipped" });
  clearProfile();
  assert.equal(loadProfile(), null);
});

test("corrupt or odd storage counts as not decided", () => {
  for (const raw of ["{", "42", "[]", "null", '"done"', "{}", '{"status":"done"}', '{"status":"done","profile":[]}',
    '{"status":"maybe"}', '{"status":"done","profile":{"kind":"alien"}}']) {
    store.data.set(PROFILE_KEY, raw);
    assert.equal(loadProfile(), null, raw);
  }
});

test("load drops unknown fields and wrong types", () => {
  store.data.set(PROFILE_KEY, JSON.stringify({
    status: "done",
    profile: { kind: "student", name: 5, degree: "phd", year: "final", interests: ["A", 3, null], cgpaScale: 7, evil: "x" },
  }));
  assert.deepEqual(loadProfile(), { status: "done", profile: { kind: "student", year: "final", interests: ["A"] } });
});

test("a profile without a kind still loads (the user skipped that far)", () => {
  saveProfile({ status: "done", profile: { name: "Asha" } });
  assert.deepEqual(loadProfile(), { status: "done", profile: { name: "Asha" } });
});

test("storage that throws or is missing never breaks", () => {
  store.throwOnSet = true;
  assert.doesNotThrow(() => saveProfile({ status: "skipped" }));
  (globalThis as { sessionStorage?: unknown }).sessionStorage = {
    getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); }, removeItem() { throw new Error("blocked"); },
  };
  assert.equal(loadProfile(), null);
  assert.doesNotThrow(() => clearProfile());
  delete (globalThis as { sessionStorage?: unknown }).sessionStorage;
  assert.equal(loadProfile(), null);
  assert.doesNotThrow(() => saveProfile({ status: "skipped" }));
});

test("option lists have unique values", () => {
  for (const list of [KINDS, DEGREES]) assert.equal(new Set(list.map((o) => o.value)).size, list.length);
});

// ---------- sanitizeProfile (server data) ----------

test("sanitizeProfile: a full student profile round-trips, CGPA included", () => {
  const p: Profile = {
    name: "Asha", kind: "student", degree: "btech", major: "CS", year: "final", cgpa: "8.4", cgpaScale: 10,
    internships: "one", internshipNote: "Backend at a startup", interests: ["Backend"], goal: "both",
  };
  assert.deepEqual(sanitizeProfile(JSON.parse(JSON.stringify(p))), p);
});

test("sanitizeProfile: CGPA on a 4-point scale is kept; other scales are dropped", () => {
  assert.deepEqual(sanitizeProfile({ kind: "student", cgpa: "3.6", cgpaScale: 4 }), { kind: "student", cgpa: "3.6", cgpaScale: 4 });
  assert.deepEqual(sanitizeProfile({ kind: "student", cgpa: "3.6", cgpaScale: 5 }), { kind: "student", cgpa: "3.6" });
});

test("sanitizeProfile: nulls, unknown keys and wrong types are dropped", () => {
  const out = sanitizeProfile({ kind: "professional", company: null, skills: ["Go", 3], led: "boss", extra: "x", experience: "3_5" });
  assert.deepEqual(out, { kind: "professional", skills: ["Go"], experience: "3_5" });
});

test("sanitizeProfile: non-objects and unknown kinds give null", () => {
  for (const bad of [null, undefined, "x", 3, [], { kind: "robot" }]) assert.equal(sanitizeProfile(bad), null);
});

test("server profile still never sends CGPA to the session start", () => {
  const p = sanitizeProfile({ kind: "student", cgpa: "9.1", cgpaScale: 10, major: "EE" })!;
  const start = toStartProfile(p)!;
  assert.equal(JSON.stringify(start).includes("9.1"), false);
  assert.ok(!("cgpa" in start));
});
