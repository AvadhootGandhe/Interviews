// The candidate's profile: which steps to ask, checks, level suggestion, and what the API gets.
// Pure, apart from the sessionStorage helpers at the bottom. Guests keep it in this tab only;
// signed-in users keep it on the server (checked with sanitizeProfile on the way in).
// Note: Node's test runner strips types, so no enums or parameter properties here.

export type Kind = "student" | "professional";
export type Degree = "btech" | "bsc" | "bca" | "mtech" | "mca" | "msc" | "other";
export type Year = "1" | "2" | "3" | "final" | "graduated";
export type Internships = "none" | "one" | "two_plus";
export type Goal = "internship" | "full_time" | "both";
export type Experience = "lt1" | "1_3" | "3_5" | "5_8" | "8_plus";
export type Led = "no" | "projects" | "people";
export type CgpaScale = 10 | 4;

export type Profile = {
  name?: string;
  kind?: Kind;
  // student
  degree?: Degree;
  degreeOther?: string; // when degree is "other"
  major?: string;
  year?: Year;
  cgpa?: string; // as typed; saved with an account, never sent to a model
  cgpaScale?: CgpaScale;
  internships?: Internships;
  internshipNote?: string;
  interests?: string[];
  goal?: Goal;
  // professional
  currentRole?: string;
  experience?: Experience;
  company?: string;
  skills?: string[];
  led?: Led;
  targetRole?: string;
};

export type StepId =
  | "name"
  | "kind"
  | "degree"
  | "year"
  | "cgpa"
  | "internships"
  | "interests"
  | "goal"
  | "currentRole"
  | "experience"
  | "company"
  | "skills"
  | "led"
  | "targetRole";

/** What POST /api/sessions accepts as `profile` (snake_case; no CGPA, by design). */
export type StartProfile = {
  kind: Kind;
  name?: string;
  degree?: string; // display label, e.g. "B.Tech / B.E." or the typed "Other"
  major?: string;
  year?: Year;
  internships?: Internships;
  internship_note?: string;
  interests?: string[];
  goal?: Goal;
  current_role?: string;
  experience?: Experience;
  company?: string;
  skills?: string[];
  led?: Led;
  target_role?: string;
};

export const LIMITS = {
  name: 80,
  text: 80, // major, role, company, target role, degreeOther, custom chip
  internshipNote: 200,
  interests: 5,
  skills: 8,
} as const;

export type Option<T extends string> = { value: T; label: string; hint?: string };

export const KINDS: Option<Kind>[] = [
  { value: "student", label: "Student", hint: "In college or just graduated" },
  { value: "professional", label: "Working professional", hint: "In a tech job now" },
];
export const DEGREES: Option<Degree>[] = [
  { value: "btech", label: "B.Tech / B.E." },
  { value: "bsc", label: "B.Sc" },
  { value: "bca", label: "BCA" },
  { value: "mtech", label: "M.Tech / M.E." },
  { value: "mca", label: "MCA" },
  { value: "msc", label: "M.Sc" },
  { value: "other", label: "Other" },
];
export const YEARS: Option<Year>[] = [
  { value: "1", label: "1st year" },
  { value: "2", label: "2nd year" },
  { value: "3", label: "3rd year" },
  { value: "final", label: "Final year" },
  { value: "graduated", label: "Graduated in the last year" },
];
export const INTERNSHIPS: Option<Internships>[] = [
  { value: "none", label: "None yet" },
  { value: "one", label: "One" },
  { value: "two_plus", label: "Two or more" },
];
export const GOALS: Option<Goal>[] = [
  { value: "internship", label: "An internship" },
  { value: "full_time", label: "My first full-time job" },
  { value: "both", label: "Both" },
];
export const EXPERIENCE: Option<Experience>[] = [
  { value: "lt1", label: "Under 1 year" },
  { value: "1_3", label: "1–3 years" },
  { value: "3_5", label: "3–5 years" },
  { value: "5_8", label: "5–8 years" },
  { value: "8_plus", label: "8+ years" },
];
export const LED: Option<Led>[] = [
  { value: "no", label: "Not yet" },
  { value: "projects", label: "I've led projects" },
  { value: "people", label: "I've managed people" },
];
export const INTEREST_CHIPS = ["Backend", "Frontend", "Full stack", "Mobile", "Data", "ML / AI", "Cloud / DevOps", "Databases", "Security"];
export const SKILL_CHIPS = [...INTEREST_CHIPS, "Java", "Python", "Go", "React", "AWS", "Kubernetes", "SQL"];
export const ROLE_SUGGESTIONS = [
  "Software Engineer", "Backend Engineer", "Frontend Engineer", "Full Stack Engineer", "Data Engineer",
  "ML Engineer", "DevOps Engineer", "Site Reliability Engineer", "QA Engineer", "Mobile Engineer",
];

/** Screen copy per step: title, and a short hint only where it prevents a mistake ("" = none). */
export const STEP_COPY: Record<StepId, { title: string; hint: string }> = {
  name: { title: "What's your name?", hint: "" },
  kind: { title: "Which describes you?", hint: "" },
  degree: { title: "What are you studying?", hint: "" },
  year: { title: "Which year are you in?", hint: "" },
  cgpa: { title: "Your CGPA", hint: "Alex never sees your grades." },
  internships: { title: "Internships so far?", hint: "" },
  interests: { title: "What interests you?", hint: "" },
  goal: { title: "What are you preparing for?", hint: "" },
  currentRole: { title: "What's your current role?", hint: "" },
  experience: { title: "Years of experience", hint: "In tech jobs, roughly." },
  company: { title: "Where do you work?", hint: "" },
  skills: { title: "Your main skills", hint: "" },
  led: { title: "Have you led people or projects?", hint: "" },
  targetRole: { title: "What role are you aiming for?", hint: "" },
};

/** Ordered steps for the current answers. Before a kind is chosen: just name and kind.
 *  "degree" also holds major (and degreeOther); "internships" also holds the optional note. */
export function stepsFor(p: Profile): StepId[] {
  if (p.kind === "student") return [...BASE_STEPS, ...STUDENT_STEPS];
  if (p.kind === "professional") return [...BASE_STEPS, ...PRO_STEPS];
  return [...BASE_STEPS];
}

/** Steps that can be skipped (everything except choosing a kind). */
export function isOptional(step: StepId): boolean {
  return step !== "kind";
}

/** A short human error for this step's current answer, or null when it is fine (empty is fine). */
export function validate(step: StepId, p: Profile): string | null {
  const tooLong = (v: string | undefined, max: number, what: string) =>
    clean(v).length > max ? `Keep ${what} under ${max} characters.` : null;
  switch (step) {
    case "name":
      return tooLong(p.name, LIMITS.name, "your name");
    case "degree":
      return tooLong(p.major, LIMITS.text, "your major") ?? (p.degree === "other" ? tooLong(p.degreeOther, LIMITS.text, "the degree") : null);
    case "cgpa": {
      const raw = clean(p.cgpa);
      if (!raw) return null;
      const scale = p.cgpaScale ?? 10;
      if (!/^\d+(\.\d+)?$/.test(raw)) return `Enter a number from 0 to ${scale}.`;
      const n = Number(raw);
      return n >= 0 && n <= scale ? null : `Enter a number from 0 to ${scale}.`;
    }
    case "internships":
      return tooLong(p.internshipNote, LIMITS.internshipNote, "the note");
    case "interests":
      return (p.interests?.length ?? 0) > LIMITS.interests ? `Pick up to ${LIMITS.interests}.` : null;
    case "skills":
      return (p.skills?.length ?? 0) > LIMITS.skills ? `Pick up to ${LIMITS.skills}.` : null;
    case "currentRole":
      return tooLong(p.currentRole, LIMITS.text, "the role");
    case "company":
      return tooLong(p.company, LIMITS.text, "the company");
    case "targetRole":
      return tooLong(p.targetRole, LIMITS.text, "the role");
    default:
      return null;
  }
}

/** A default level from the role's available levels, or null when there is no basis. */
export function suggestLevel(p: Profile | null, levels: string[]): string | null {
  if (!p) return null;
  let want: string | null = null;
  if (p.kind === "student") want = "Fresher";
  else if (p.kind === "professional" && p.experience) want = EXPERIENCE_LEVEL[p.experience] ?? null;
  return want && levels.includes(want) ? want : null;
}

/** One quiet line for the Start page, e.g. "Student · B.Tech / B.E., Final year". */
export function summaryLine(p: Profile): string {
  if (p.kind === "student") {
    const detail = [degreeLabel(p), labelOf(YEARS, p.year)].filter(Boolean).join(", ");
    return detail ? `Student · ${detail}` : "Student";
  }
  if (p.kind === "professional") {
    const detail = [clean(p.currentRole), labelOf(EXPERIENCE, p.experience)].filter(Boolean).join(", ");
    return detail ? `Working professional · ${detail}` : "Working professional";
  }
  return clean(p.name);
}

/** Review rows: label + display value, in step order, only answered steps. */
export function reviewRows(p: Profile): { step: StepId; label: string; value: string }[] {
  const rows: { step: StepId; label: string; value: string }[] = [];
  for (const step of stepsFor(p)) {
    const value = displayValue(step, p);
    if (value) rows.push({ step, label: REVIEW_LABEL[step], value });
  }
  return rows;
}

/** What the API gets. Null without a kind. Trims text, drops empties and the CGPA. */
export function toStartProfile(p: Profile): StartProfile | null {
  if (p.kind !== "student" && p.kind !== "professional") return null;
  const out: StartProfile = { kind: p.kind };
  const put = <K extends keyof StartProfile>(k: K, v: StartProfile[K] | undefined | "") => {
    if (v === undefined || v === "" || (Array.isArray(v) && v.length === 0)) return;
    out[k] = v as StartProfile[K];
  };
  put("name", cap(p.name, LIMITS.name));
  if (p.kind === "student") {
    put("degree", degreeLabel(p) && cap(degreeLabel(p), LIMITS.text));
    put("major", cap(p.major, LIMITS.text));
    put("year", oneOf(YEARS, p.year));
    const internships = oneOf(INTERNSHIPS, p.internships);
    put("internships", internships);
    if (internships && internships !== "none") put("internship_note", cap(p.internshipNote, LIMITS.internshipNote));
    put("interests", chips(p.interests, LIMITS.interests));
    put("goal", oneOf(GOALS, p.goal));
  } else {
    put("current_role", cap(p.currentRole, LIMITS.text));
    put("experience", oneOf(EXPERIENCE, p.experience));
    put("company", cap(p.company, LIMITS.text));
    put("skills", chips(p.skills, LIMITS.skills));
    put("led", oneOf(LED, p.led));
    put("target_role", cap(p.targetRole, LIMITS.text));
  }
  return out;
}

/** Shape-check a profile from storage or the server: known fields with the right types only.
 *  Anything that is not an object, or has an unknown kind, gives null. */
export function sanitizeProfile(d: unknown): Profile | null {
  return isObject(d) ? sanitize(d) : null;
}

export const PROFILE_KEY = "interview.profile";
export type ProfileState = { status: "skipped" } | { status: "done"; profile: Profile };

/** Shape-checked load: anything unexpected counts as "not decided yet" (null). */
export function loadProfile(): ProfileState | null {
  try {
    const raw = globalThis.sessionStorage?.getItem(PROFILE_KEY);
    if (!raw) return null;
    const data: unknown = JSON.parse(raw);
    if (!isObject(data)) return null;
    if (data.status === "skipped") return { status: "skipped" };
    if (data.status === "done" && isObject(data.profile)) {
      const profile = sanitize(data.profile);
      return profile ? { status: "done", profile } : null;
    }
    return null;
  } catch {
    return null;
  }
}

export function saveProfile(s: ProfileState): void {
  try {
    globalThis.sessionStorage?.setItem(PROFILE_KEY, JSON.stringify(s));
  } catch {
    /* storage full or blocked: the profile still works until refresh */
  }
}

export function clearProfile(): void {
  try {
    globalThis.sessionStorage?.removeItem(PROFILE_KEY);
  } catch {
    /* ignore */
  }
}

// ---------- private helpers ----------

const BASE_STEPS: StepId[] = ["name", "kind"];
const STUDENT_STEPS: StepId[] = ["degree", "year", "cgpa", "internships", "interests", "goal"];
const PRO_STEPS: StepId[] = ["currentRole", "experience", "company", "skills", "led", "targetRole"];

const EXPERIENCE_LEVEL: Record<Experience, string> = {
  lt1: "Fresher", "1_3": "SDE-1", "3_5": "SDE-2", "5_8": "Senior", "8_plus": "Senior",
};

const REVIEW_LABEL: Record<StepId, string> = {
  name: "Name", kind: "About you", degree: "Studying", year: "Year", cgpa: "CGPA",
  internships: "Internships", interests: "Interests", goal: "Preparing for",
  currentRole: "Current role", experience: "Experience", company: "Company", skills: "Skills",
  led: "Leadership", targetRole: "Aiming for",
};

const clean = (v: unknown): string => (typeof v === "string" ? v.trim().replace(/\s+/g, " ") : "");
const cap = (v: unknown, max: number): string => clean(v).slice(0, max).trim();
const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

function labelOf<T extends string>(options: Option<T>[], v: unknown): string {
  return options.find((o) => o.value === v)?.label ?? "";
}
function oneOf<T extends string>(options: Option<T>[], v: unknown): T | undefined {
  return options.find((o) => o.value === v)?.value;
}
function chips(v: unknown, max: number): string[] {
  if (!Array.isArray(v)) return [];
  const seen = new Set<string>();
  const out: string[] = [];
  for (const item of v) {
    const c = cap(item, LIMITS.text);
    if (!c || seen.has(c.toLowerCase())) continue;
    seen.add(c.toLowerCase());
    out.push(c);
    if (out.length >= max) break;
  }
  return out;
}
function degreeLabel(p: Profile): string {
  if (p.degree === "other") return clean(p.degreeOther) || "Other";
  return labelOf(DEGREES, p.degree);
}

function displayValue(step: StepId, p: Profile): string {
  switch (step) {
    case "name": return clean(p.name);
    case "kind": return labelOf(KINDS, p.kind);
    case "degree": {
      const d = p.degree ? degreeLabel(p) : "";
      const m = clean(p.major);
      return d && m ? `${d}, ${m}` : d || m;
    }
    case "year": return labelOf(YEARS, p.year);
    case "cgpa": {
      const c = clean(p.cgpa);
      return c ? `${c} out of ${p.cgpaScale ?? 10}` : "";
    }
    case "internships": {
      const i = labelOf(INTERNSHIPS, p.internships);
      const note = p.internships && p.internships !== "none" ? clean(p.internshipNote) : "";
      return i && note ? `${i} · ${note}` : i;
    }
    case "interests": return chips(p.interests, LIMITS.interests).join(", ");
    case "goal": return labelOf(GOALS, p.goal);
    case "currentRole": return clean(p.currentRole);
    case "experience": return labelOf(EXPERIENCE, p.experience);
    case "company": return clean(p.company);
    case "skills": return chips(p.skills, LIMITS.skills).join(", ");
    case "led": return labelOf(LED, p.led);
    case "targetRole": return clean(p.targetRole);
  }
}

/** Keep only known fields with the right types; a bad kind means no usable profile. */
function sanitize(d: Record<string, unknown>): Profile | null {
  const kind = oneOf(KINDS, d.kind);
  if (d.kind !== undefined && !kind) return null;
  const p: Profile = {};
  const str = (k: keyof Profile) => {
    if (typeof d[k] === "string") (p as Record<string, unknown>)[k] = d[k];
  };
  (["name", "degreeOther", "major", "cgpa", "internshipNote", "currentRole", "company", "targetRole"] as const).forEach(str);
  if (kind) p.kind = kind;
  p.degree = oneOf(DEGREES, d.degree);
  p.year = oneOf(YEARS, d.year);
  p.internships = oneOf(INTERNSHIPS, d.internships);
  p.goal = oneOf(GOALS, d.goal);
  p.experience = oneOf(EXPERIENCE, d.experience);
  p.led = oneOf(LED, d.led);
  if (d.cgpaScale === 10 || d.cgpaScale === 4) p.cgpaScale = d.cgpaScale;
  if (Array.isArray(d.interests)) p.interests = d.interests.filter((x): x is string => typeof x === "string");
  if (Array.isArray(d.skills)) p.skills = d.skills.filter((x): x is string => typeof x === "string");
  for (const k of Object.keys(p) as (keyof Profile)[]) if (p[k] === undefined) delete p[k];
  return p;
}
