// Sign-in helpers: field checks with plain messages, and the "guest in this tab" choice.
// Pure, apart from the sessionStorage helpers at the bottom.
// Note: Node's test runner strips types, so no enums or parameter properties here.

export type AuthMode = "login" | "signup";

export const PASSWORD_MIN = 8;
export const EMAIL_MAX = 254;

export const MESSAGES = {
  emailMissing: "Enter your email address.",
  emailInvalid: "Enter an email address like name@example.com.",
  passwordMissing: "Enter your password.",
  passwordShort: `Use at least ${PASSWORD_MIN} characters.`,
  confirmMissing: "Enter your password again.",
  confirmMismatch: "Passwords don't match.",
} as const;

/** Trimmed and lower-cased, so "Asha@Mail.com " and "asha@mail.com" are one account. */
export function normalizeEmail(email: string): string {
  return email.trim().toLowerCase();
}

/** null when the email looks usable, otherwise a message to show under the field. */
export function validateEmail(email: string): string | null {
  const e = email.trim();
  if (!e) return MESSAGES.emailMissing;
  if (e.length > EMAIL_MAX || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(e)) return MESSAGES.emailInvalid;
  return null;
}

/** New passwords need PASSWORD_MIN characters; signing in only needs one typed. Spaces count. */
export function validatePassword(password: string, mode: AuthMode = "signup"): string | null {
  if (!password) return MESSAGES.passwordMissing;
  if (mode === "signup" && [...password].length < PASSWORD_MIN) return MESSAGES.passwordShort;
  return null;
}

/** Creating an account: the second password must be typed and match exactly. */
export function validateConfirm(password: string, confirm: string): string | null {
  if (!confirm) return MESSAGES.confirmMissing;
  if (confirm !== password) return MESSAGES.confirmMismatch;
  return null;
}

export type FieldErrors = { email: string | null; password: string | null; confirm: string | null };

/** `confirm` is only checked when creating an account. */
export function validateCredentials(email: string, password: string, mode: AuthMode, confirm = ""): FieldErrors {
  return {
    email: validateEmail(email),
    password: validatePassword(password, mode),
    confirm: mode === "signup" ? validateConfirm(password, confirm) : null,
  };
}

export const hasErrors = (e: FieldErrors): boolean => e.email !== null || e.password !== null || e.confirm !== null;

// ---------- "Continue as guest", remembered for this tab ----------

export const GUEST_KEY = "interview.guest";

export function loadGuest(): boolean {
  try {
    return globalThis.sessionStorage?.getItem(GUEST_KEY) === "1";
  } catch {
    return false;
  }
}

export function saveGuest(on: boolean): void {
  try {
    if (on) globalThis.sessionStorage?.setItem(GUEST_KEY, "1");
    else globalThis.sessionStorage?.removeItem(GUEST_KEY);
  } catch {
    /* blocked storage: the choice lasts until refresh */
  }
}
