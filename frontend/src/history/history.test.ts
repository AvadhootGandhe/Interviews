import assert from "node:assert/strict";
import { test } from "node:test";
import { UNDATED, formatWhen, groupByMonth, modeLabel, type HistoryRow } from "./history.ts";

const at = (y: number, m: number, d: number, h = 10, min = 0) => new Date(y, m, d, h, min).getTime() / 1000;
const row = (id: string, started_at: number | null): HistoryRow => ({
  session_id: id, company: "Amazon", role_title: "Software Development Engineer", level: "SDE-1", mode: "behavioral",
  started_at, done: true,
});

test("groupByMonth: newest first, one group per month, undated last", () => {
  const groups = groupByMonth([
    row("old", at(2026, 9, 2)), row("none", null), row("new", at(2026, 10, 4)), row("mid", at(2026, 10, 1)),
  ], "en-GB");
  assert.deepEqual(groups.map((g) => g.title), ["November 2026", "October 2026", UNDATED]);
  assert.deepEqual(groups[0].rows.map((r) => r.session_id), ["new", "mid"]);
  assert.deepEqual(groups[2].rows.map((r) => r.session_id), ["none"]);
});

test("groupByMonth: same month in different years are separate groups", () => {
  const groups = groupByMonth([row("a", at(2026, 0, 5)), row("b", at(2025, 0, 5))], "en-GB");
  assert.equal(groups.length, 2);
});

test("groupByMonth: empty list gives no groups, input is not mutated", () => {
  assert.deepEqual(groupByMonth([]), []);
  const input = [row("a", at(2025, 0, 5)), row("b", at(2026, 0, 5))];
  groupByMonth(input);
  assert.equal(input[0].session_id, "a");
});

test("formatWhen: today and yesterday read naturally", () => {
  const now = new Date(2026, 10, 4, 18, 0);
  assert.match(formatWhen(at(2026, 10, 4, 14, 30), now, "en-GB"), /^Today, 14:30$/);
  assert.match(formatWhen(at(2026, 10, 3, 9, 5), now, "en-GB"), /^Yesterday, 0?9:05$/);
});

test("formatWhen: older dates show weekday and day; the year only when it differs", () => {
  const now = new Date(2026, 10, 4, 18, 0);
  const thisYear = formatWhen(at(2026, 9, 20, 8, 0), now, "en-GB");
  assert.match(thisYear, /20 Oct/);
  assert.ok(!thisYear.includes("2026"));
  assert.match(formatWhen(at(2025, 9, 20, 8, 0), now, "en-GB"), /2025/);
});

test("formatWhen: missing or bad dates give an empty string", () => {
  for (const bad of [null, 0, -5, Number.NaN]) assert.equal(formatWhen(bad as number | null), "");
});

test("modeLabel", () => {
  assert.equal(modeLabel("resume"), "Resume");
  assert.equal(modeLabel("behavioral"), "Behavioral");
});
