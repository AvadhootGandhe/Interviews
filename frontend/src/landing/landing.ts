// Whether this tab has already moved past the landing page. Remembered per tab, like "Continue as guest".

export const LANDED_KEY = "interview.landed";

export function loadLanded(): boolean {
  try {
    return globalThis.sessionStorage?.getItem(LANDED_KEY) === "1";
  } catch {
    return false;
  }
}

export function saveLanded(): void {
  try {
    globalThis.sessionStorage?.setItem(LANDED_KEY, "1");
  } catch {
    /* blocked storage: the landing page shows again after a refresh */
  }
}
