// Search suggestions: a short ranked list of items for what the user typed, plus the matched
// range for bold highlighting. Case, accents, spaces and punctuation are ignored, so
// "google cloud", "google-cloud" and "googlecloud" all find "Google-Cloud" and "GoogleCloud".
// Never builds a RegExp from user text.

export const MAX_SUGGESTIONS = 8;
const MAX_QUERY = 200; // longer queries are cut; nothing that long is a name

const BOUNDARY = new Set([" ", "-", "_", ".", "(", "/"]);
const MARKS = /\p{M}/gu; // combining accents left by NFD
const KEEP = /[\p{L}\p{N}]/u; // letters and digits are all that count

type Folded = {
  text: string; // lowercased letters and digits only
  origin: number[]; // for each folded char: index of its source char in the original
  originEnd: number[]; // ... and the index just past that source char
  starts: number[]; // folded indices where a word begins (after a boundary char), 0 included
};

function fold(s: string): Folded {
  let text = "";
  const origin: number[] = [];
  const originEnd: number[] = [];
  const starts: number[] = [];
  let atStart = true;
  let i = 0;
  for (const ch of s) {
    const end = i + ch.length;
    if (BOUNDARY.has(ch)) {
      atStart = true;
    } else {
      const piece = ch.normalize("NFD").replace(MARKS, "").toLowerCase();
      let added = false;
      for (const c of piece) {
        if (!KEEP.test(c)) continue;
        if (!added && atStart) starts.push(text.length);
        added = true;
        for (let k = 0; k < c.length; k++) {
          origin.push(i);
          originEnd.push(end);
        }
        text += c;
      }
      if (added) atStart = false;
    }
    i = end;
  }
  return { text, origin, originEnd, starts };
}

const foldQuery = (query: string): string => fold(query.trim().slice(0, MAX_QUERY)).text;

/** Where q sits in a folded item, and how good the match is (lower is better), or null. */
function locate(q: string, item: Folded): { tier: number; at: number } | null {
  if (!q) return null;
  if (item.text === q) return { tier: 0, at: 0 };
  if (item.text.startsWith(q)) return { tier: 1, at: 0 };
  for (const s of item.starts) {
    if (s > 0 && item.text.startsWith(q, s)) return { tier: 2, at: s };
  }
  const at = item.text.indexOf(q);
  return at >= 0 ? { tier: 3, at } : null;
}

/**
 * Up to `limit` items matching `query`, best first: exact, then starts with, then a word starts
 * with, then contains. Ties go to the shorter item, then alphabetical. Empty query → [].
 */
export function suggest(query: string, items: readonly string[], limit = MAX_SUGGESTIONS): string[] {
  const max = Math.floor(limit);
  if (!(max > 0)) return [];
  const q = foldQuery(query);
  if (!q) return [];
  const seen = new Set<string>();
  const hits: { item: string; tier: number }[] = [];
  for (const item of items) {
    if (seen.has(item)) continue;
    seen.add(item);
    const hit = locate(q, fold(item));
    if (hit) hits.push({ item, tier: hit.tier });
  }
  hits.sort(
    (a, b) =>
      a.tier - b.tier ||
      a.item.length - b.item.length ||
      a.item.localeCompare(b.item, undefined, { sensitivity: "base" }) ||
      (a.item < b.item ? -1 : a.item > b.item ? 1 : 0),
  );
  return hits.slice(0, max).map((h) => h.item);
}

/** The [start, end) range of `item` (original string) that matched `query`, for bold text; null if none. */
export function matchRange(query: string, item: string): [number, number] | null {
  const q = foldQuery(query);
  const f = fold(item);
  const hit = locate(q, f);
  if (!hit) return null;
  return [f.origin[hit.at], f.originEnd[hit.at + q.length - 1]];
}
