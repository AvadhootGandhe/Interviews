// The interview lives in sessionStorage so a refresh returns to the same place.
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
  finalSeen: boolean;
  view: "interview" | "report";
  messages: Message[];
};

const KEY = "interview.session";

export function loadSession(): SavedSession | null {
  try {
    const raw = sessionStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as SavedSession) : null;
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
