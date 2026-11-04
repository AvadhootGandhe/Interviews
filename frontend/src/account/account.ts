// Pure helpers for the profile circle and the profile page: initials and the name to show.

/** 1-2 capital letters for the avatar, from a name, else from the email before the @. "" when there is neither. */
export function initialsFor(name?: string | null, email?: string | null): string {
  const words = (name ?? "").trim().split(/\s+/).filter(Boolean);
  if (words.length > 0) {
    const first = firstLetter(words[0]);
    const last = words.length > 1 ? firstLetter(words[words.length - 1]) : "";
    return (first + last).toLocaleUpperCase();
  }
  const local = (email ?? "").trim().split("@")[0] ?? "";
  const parts = local.split(/[._\-+]+/).filter(Boolean);
  if (parts.length === 0) return "";
  const first = firstLetter(parts[0]);
  const second = parts.length > 1 ? firstLetter(parts[1]) : "";
  return (first + second).toLocaleUpperCase();
}

/** The heading on the profile page. */
export function displayName(name?: string | null): string {
  const n = (name ?? "").trim();
  return n || "Your profile";
}

/** First letter of a word, skipping digits and symbols; whole characters, so accents and emoji stay intact. */
function firstLetter(word: string): string {
  for (const ch of word) {
    if (/\p{L}/u.test(ch)) return ch;
  }
  return "";
}
