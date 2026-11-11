// The interview lives in sessionStorage so a refresh returns to the same place.
import type { EndReason } from "./api";

export type Message = {
  id: string;
  role: "interviewer" | "candidate";
  text: string;
  final?: boolean; // the interviewer's "last question" message
};

export type SavedSession = {
  sessionId: string;
  name: string;
  company: string;
  role: string; // data key
  roleTitle?: string; // real job title, for display
  level: string;
  mode?: "behavioral" | "resume";
  voice: boolean; // the server can do voice
  voiceOn: boolean; // the candidate is using it
  voiceNote?: string; // why voice was switched off at the start
  endsAt: number; // epoch seconds
  done: boolean;
  warnings?: number; // conduct warnings Alex has given (1 or 2); older saved sessions have none
  endReason?: EndReason; // why it ended, once done
  finalSeen: boolean;
  view: "interview" | "report";
  messages: Message[];
};

const KEY = "interview.session";

// A light shape check: only the fields the app can't work without. Newer optional fields
// (warnings, endReason) may be missing, so sessions saved by an older version still load.
function isSession(v: unknown): v is SavedSession {
  if (!v || typeof v !== "object" || Array.isArray(v)) return false;
  const s = v as Partial<SavedSession>;
  return typeof s.sessionId === "string" && Array.isArray(s.messages);
}

export function loadSession(): SavedSession | null {
  try {
    const raw = sessionStorage.getItem(KEY);
    const data: unknown = raw ? JSON.parse(raw) : null;
    return isSession(data) ? data : null;
  } catch {
    return null;
  }
}

export function saveSession(s: SavedSession): void {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(s));
  } catch {
    /* storage full or blocked: the interview still works, just not across refresh */
  }
}

export function clearSession(): void {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    /* ignore */
  }
}

let counter = 0;
export const newId = (): string => `${Date.now()}-${counter++}`;
