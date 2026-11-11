import type { Profile, StartProfile } from "./profile/profile";

export type Reply = {
  message: string;
  done: boolean;
  ends_at: number; // epoch seconds
  is_final_question: boolean;
  warning?: number; // 1 or 2 when Alex warned the candidate about conduct this turn, else 0
  end_reason?: EndReason | null; // set once the interview is done
};
/** Why an interview ended: it ran its course, the candidate ended it, or repeated off-topic or disrespectful replies. */
export type EndReason = "completed" | "candidate" | "conduct";
// `name` is the data key sent back to the server; `title` is the real job title shown.
export type Role = { name: string; title: string; levels: string[] };
export type Company = { name: string; roles: Role[] };
// `accounts` is false when the server has no database: then there is no sign-in at all.
export type CompaniesReply = { companies: Company[]; voice: boolean; accounts?: boolean };
export type StartReply = Reply & { session_id: string; voice: boolean; role_title: string };
export type VoiceToken = { token: string; url: string; expires_in: number; silence_ms: number };
export type ResumeKind = "experience" | "project" | "leadership" | "education" | "achievement";
export type ResumeItem = {
  id: string;
  kind: ResumeKind;
  title: string;
  organization: string;
  period: string;
  summary: string;
  bullets: string[];
  technologies: string[];
};
export type Resume = { headline: string; skills: string[]; items: ResumeItem[] };
export type ResumeUpload = { resume_id: string; resume: Resume };
export type Mode = "behavioral" | "resume";
export type Mix = "technical" | "balanced" | "behavioral";
export type StartParams = {
  name: string;
  company: string;
  role: string;
  level: string;
  mode?: Mode;
  resume_id?: string;
  resume?: Resume; // sent back, so any server instance can start it (none keeps a copy)
  item_ids?: string[];
  mix?: Mix;
  profile?: StartProfile | null; // background for Alex; no grades
};
export type Journey = { nodes: { id: string; label: string; parent: string | null }[] };
export type PillarReport = { lacked: boolean; reason: string; judged?: boolean };
export type Report = {
  pillars: Record<string, PillarReport>;
  topics_to_improve: string[];
};

export type User = { id: string; email: string };
export type Credentials = { email: string; password: string };
/** One row of "Past interviews". `started_at` is epoch seconds. */
export type InterviewSummary = {
  session_id: string;
  company: string;
  role_title: string;
  level: string;
  mode: Mode;
  started_at: number | null;
  done: boolean;
};
/** A saved interview, read back without any model call. */
export type SavedInterview = InterviewSummary & {
  candidate_name: string;
  transcript: unknown;
  report: Report | null;
  journey: Journey | null;
  end_reason?: EndReason | null;
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  let res: Response;
  try {
    const json = typeof init?.body === "string"; // FormData sets its own multipart header
    res = await fetch(`/api${path}`, {
      ...init,
      credentials: "same-origin", // the sign-in cookie
      headers: json ? { "Content-Type": "application/json" } : undefined,
    });
  } catch {
    throw new ApiError(0, "Can't reach the interview server. Check that the backend is running.");
  }
  if (!res.ok) {
    let detail = "Something went wrong. Please try again.";
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* keep the default message */
    }
    throw new ApiError(res.status, detail);
  }
  return res;
}

const request = async <T>(path: string, init?: RequestInit): Promise<T> => {
  const res = await send(path, init);
  return (res.status === 204 ? undefined : res.json()) as Promise<T>; // 204 has no body
};
const post = (body?: unknown): RequestInit => ({ method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
const put = (body: unknown): RequestInit => ({ method: "PUT", body: JSON.stringify(body) });

export const api = {
  companies: () => request<CompaniesReply>("/companies"),
  start: (params: StartParams) => request<StartReply>("/sessions", post(params)),
  uploadResume: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<ResumeUpload>("/resume", { method: "POST", body: form });
  },
  answer: (sessionId: string, text: string) => request<Reply>(`/sessions/${sessionId}/answer`, post({ text })),
  end: (sessionId: string) => request<Reply>(`/sessions/${sessionId}/end`, post()),
  report: (sessionId: string) => request<Report>(`/sessions/${sessionId}/report`),
  journey: (sessionId: string) => request<Journey>(`/sessions/${sessionId}/journey`),
  voiceToken: (sessionId: string) => request<VoiceToken>(`/sessions/${sessionId}/voice/token`, post()),
  voiceSpeak: async (sessionId: string, text: string): Promise<Blob> =>
    (await send(`/sessions/${sessionId}/voice/speak`, post({ text }))).blob(),

  // accounts (only when `accounts` is true)
  signup: (c: Credentials) => request<{ user: User }>("/auth/signup", post(c)),
  login: (c: Credentials) => request<{ user: User }>("/auth/login", post(c)),
  logout: () => request<void>("/auth/logout", post()),
  logoutAll: () => request<void>("/auth/logout-all", post()), // every device
  me: () => request<{ user: User | null }>("/auth/me"),
  // the signed-in user's profile (CGPA included; it is stored, never sent to a model)
  getProfile: () => request<{ profile: Profile | null }>("/me/profile"),
  putProfile: (profile: Profile) => request<{ profile: Profile }>("/me/profile", put({ profile })),
  interviews: () => request<{ interviews: InterviewSummary[] }>("/me/interviews"),
  interview: (id: string) => request<SavedInterview>(`/me/interviews/${encodeURIComponent(id)}`),
};
