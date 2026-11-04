export const INTERVIEWER = "Alex";
export const GENERAL = "General"; // the "no specific company" entry from the server

export const companyLabel = (name: string): string => (name === GENERAL ? "General (no company)" : name);
export const companyShort = (name: string): string => (name === GENERAL ? "No specific company" : name);

const LEVEL_LABEL: Record<string, string> = {
  Fresher: "Fresher",
  "SDE-1": "SDE-1",
  "SDE-2": "SDE-2",
  Senior: "Senior (SDE-3+)",
};
export const levelLabel = (level: string): string => LEVEL_LABEL[level] ?? level;
