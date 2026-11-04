// Pages for the big caption: it never scrolls. Words are measured once in a hidden copy,
// grouped into lines, and shown at most a few lines at a time, like subtitles.

/** Line number of each word, from the words' measured top offsets (px). */
export function linesOf(tops: number[], tolerance = 2): number[] {
  const out: number[] = [];
  let line = 0;
  let lineTop = tops.length ? tops[0] : 0;
  for (const top of tops) {
    if (top > lineTop + tolerance) {
      line++;
      lineTop = top;
    }
    out.push(line);
  }
  return out;
}

/** Word ranges [start, end) of at most `perPage` lines each. */
export function pagesFromLines(lineOfWord: number[], perPage: number): [number, number][] {
  const per = Math.max(1, Math.floor(perPage));
  const pages: [number, number][] = [];
  let start = 0;
  for (let i = 1; i <= lineOfWord.length; i++) {
    const startPage = Math.floor(lineOfWord[start] / per);
    if (i === lineOfWord.length || Math.floor(lineOfWord[i] / per) !== startPage) {
      pages.push([start, i]);
      start = i;
    }
  }
  return pages;
}

/** The page that holds word `index` (clamped). */
export function pageOf(pages: [number, number][], index: number): number {
  if (!pages.length) return 0;
  const i = pages.findIndex(([s, e]) => index >= s && index < e);
  return i >= 0 ? i : index < 0 ? 0 : pages.length - 1;
}
