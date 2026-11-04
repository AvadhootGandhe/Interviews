// Past interviews: group the server's list by month and format each row's date.
// Pure: the locale and "now" are parameters, so tests are stable.
// Note: Node's test runner strips types, so no enums or parameter properties here.

export type HistoryRow = {
  session_id: string;
  company: string;
  role_title: string;
  level: string;
  mode: string;
  started_at: number | null; // epoch seconds
  done: boolean;
};

export type HistoryGroup<T extends HistoryRow> = { key: string; title: string; rows: T[] };

export const UNDATED = "Undated";

/** Newest first, then grouped by calendar month ("November 2026"). Rows without a date go last. */
export function groupByMonth<T extends HistoryRow>(rows: T[], locale?: string): HistoryGroup<T>[] {
  const sorted = [...rows].sort((a, b) => (b.started_at ?? -Infinity) - (a.started_at ?? -Infinity));
  const groups: HistoryGroup<T>[] = [];
  for (const row of sorted) {
    const d = toDate(row.started_at);
    const key = d ? `${d.getFullYear()}-${d.getMonth()}` : UNDATED;
    let g = groups[groups.length - 1];
    if (!g || g.key !== key) {
      const title = d ? d.toLocaleDateString(locale, { month: "long", year: "numeric" }) : UNDATED;
      g = { key, title, rows: [] };
      groups.push(g);
    }
    g.rows.push(row);
  }
  return groups;
}

/** "Today, 14:30", "Yesterday, 09:05", or "Tue 4 Nov, 14:30" (the year only when it differs). */
export function formatWhen(startedAt: number | null, now: Date = new Date(), locale?: string): string {
  const d = toDate(startedAt);
  if (!d) return "";
  const time = d.toLocaleTimeString(locale, { hour: "numeric", minute: "2-digit" });
  const days = dayDiff(d, now);
  if (days === 0) return `Today, ${time}`;
  if (days === 1) return `Yesterday, ${time}`;
  const date = d.toLocaleDateString(locale, {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: d.getFullYear() === now.getFullYear() ? undefined : "numeric",
  });
  return `${date}, ${time}`;
}

export const modeLabel = (mode: string): string => (mode === "resume" ? "Resume" : "Behavioral");

function toDate(seconds: number | null): Date | null {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds <= 0) return null;
  return new Date(seconds * 1000);
}

/** Whole calendar days from `d` to `now` (local time). */
function dayDiff(d: Date, now: Date): number {
  const a = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const b = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  return Math.round((b - a) / 86_400_000);
}
