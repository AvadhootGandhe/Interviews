// Sign in or create an account: a small daylight hero, one frosted card (email + password,
// plus the password typed again when creating an account),
// and a quiet "Continue as guest".
// Shown before everything else only when the server has accounts and nobody is signed in.
import { useRef, useState, type FormEvent } from "react";
import { ApiError, api, type User } from "../api";
import Ribbon from "../components/Ribbon";
import Segmented from "../components/Segmented";
import { PASSWORD_MIN, hasErrors, normalizeEmail, validateCredentials, type AuthMode } from "../auth/auth";

type Props = { onSignedIn: (user: User) => void; onGuest: () => void; initialMode?: AuthMode };

const MODES = [
  { value: "login" as const, label: "Sign in" },
  { value: "signup" as const, label: "Create account" },
];

const NO_ERRORS = { email: null, password: null, confirm: null };

export default function Account({ onSignedIn, onGuest, initialMode = "login" }: Props) {
  const [mode, setMode] = useState<AuthMode>(initialMode);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState(""); // creating an account: the password typed again
  const [showPassword, setShowPassword] = useState(false);
  const [tried, setTried] = useState(false); // field errors show after the first submit, then update live
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const emailRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);
  const confirmRef = useRef<HTMLInputElement>(null);

  const errors = tried ? validateCredentials(email, password, mode, confirm) : NO_ERRORS;
  const signup = mode === "signup";

  const switchMode = (next: AuthMode) => {
    setMode(next);
    setConfirm("");
    setTried(false);
    setFormError(null);
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    const check = validateCredentials(email, password, mode, confirm);
    setTried(true);
    setFormError(null);
    if (hasErrors(check)) {
      (check.email ? emailRef : check.password ? passwordRef : confirmRef).current?.focus();
      return;
    }
    setBusy(true);
    try {
      const creds = { email: normalizeEmail(email), password };
      const { user } = signup ? await api.signup(creds) : await api.login(creds);
      onSignedIn(user);
    } catch (err) {
      setFormError((err as ApiError).message);
      setBusy(false);
    }
  };

  const passwordHint = signup ? `At least ${PASSWORD_MIN} characters.` : null;
  const passwordDescribedBy = errors.password ? "account-password-error" : passwordHint ? "account-password-hint" : undefined;

  return (
    <main className="daylight account-page">
      <div className="account">
        <header className="account__header">
          <p className="eyebrow">Practice out loud</p>
          <h1 className="account__title">{signup ? "Create your account" : "Welcome back"}</h1>
        </header>

        <div className="account__stage">
          <Ribbon className="account__ribbon" />
          <div className="account__card frost">
            <Segmented label="Account" options={MODES} value={mode} onChange={switchMode} />

            <form className="account__form" onSubmit={submit} noValidate aria-busy={busy}>
              <div className="field">
                <label className="field__label" htmlFor="account-email">
                  Email
                </label>
                <input
                  ref={emailRef}
                  id="account-email"
                  className="field__input"
                  type="email"
                  name="email"
                  autoComplete="email"
                  autoCapitalize="none"
                  spellCheck={false}
                  inputMode="email"
                  placeholder="name@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  aria-invalid={errors.email ? true : undefined}
                  aria-describedby={errors.email ? "account-email-error" : undefined}
                />
                {errors.email && (
                  <p className="field__error" id="account-email-error">
                    {errors.email}
                  </p>
                )}
              </div>

              <div className="field">
                <label className="field__label" htmlFor="account-password">
                  Password
                </label>
                <div className="field__control">
                  <input
                    ref={passwordRef}
                    id="account-password"
                    className="field__input"
                    type={showPassword ? "text" : "password"}
                    name="password"
                    autoComplete={signup ? "new-password" : "current-password"}
                    autoCapitalize="none"
                    spellCheck={false}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    aria-invalid={errors.password ? true : undefined}
                    aria-describedby={passwordDescribedBy}
                  />
                  <button
                    type="button"
                    className="field__reveal"
                    onClick={() => setShowPassword((v) => !v)}
                    aria-controls={signup ? "account-password account-confirm" : "account-password"}
                    aria-pressed={showPassword}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                  >
                    {showPassword ? "Hide" : "Show"}
                  </button>
                </div>
                {errors.password ? (
                  <p className="field__error" id="account-password-error">
                    {errors.password}
                  </p>
                ) : (
                  passwordHint && (
                    <p className="field__hint" id="account-password-hint">
                      {passwordHint}
                    </p>
                  )
                )}
              </div>

              {signup && (
                <div className="field">
                  <label className="field__label" htmlFor="account-confirm">
                    Confirm password
                  </label>
                  <input
                    ref={confirmRef}
                    id="account-confirm"
                    className="field__input"
                    type={showPassword ? "text" : "password"}
                    name="confirm-password"
                    autoComplete="new-password"
                    autoCapitalize="none"
                    spellCheck={false}
                    value={confirm}
                    onChange={(e) => setConfirm(e.target.value)}
                    aria-invalid={errors.confirm ? true : undefined}
                    aria-describedby={errors.confirm ? "account-confirm-error" : undefined}
                  />
                  {errors.confirm && (
                    <p className="field__error" id="account-confirm-error">
                      {errors.confirm}
                    </p>
                  )}
                </div>
              )}

              {formError && (
                <p className="account__error" role="alert">
                  {formError}
                </p>
              )}

              <button type="submit" className="pill pill--primary pill--block" disabled={busy}>
                {busy ? (signup ? "Creating account…" : "Signing in…") : signup ? "Create account" : "Sign in"}
              </button>
            </form>
          </div>
        </div>

        <div className="account__guest">
          <button type="button" className="link" onClick={onGuest}>
            Continue as guest
          </button>
          <p className="footnote">Guests keep nothing after this tab closes.</p>
        </div>
      </div>
    </main>
  );
}
