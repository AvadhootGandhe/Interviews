// Profile flow form: Welcome, then one question per screen (branching on Student / Professional), then Review.
// The parent saves it: in this tab for guests, on the server for signed-in users.
import { useEffect, useRef, useState, type FormEvent } from "react";
import ChipPicker from "../components/ChipPicker";
import ChoiceList from "../components/ChoiceList";
import Ribbon from "../components/Ribbon";
import Segmented from "../components/Segmented";
import {
  DEGREES, EXPERIENCE, GOALS, INTEREST_CHIPS, INTERNSHIPS, KINDS, LED, LIMITS, ROLE_SUGGESTIONS, SKILL_CHIPS,
  STEP_COPY, YEARS, isOptional, reviewRows, stepsFor, validate,
  type CgpaScale, type Profile as ProfileData, type StepId,
} from "../profile/profile";

type Props = {
  initial: ProfileData | null;
  onDone: (p: ProfileData) => void;
  onSkip: () => void;
  savedToAccount?: boolean; // signed in: the profile is kept with the account, not just this tab
};

// Where the flow is: the welcome screen, a step (by id), or the review list.
type At = { screen: "welcome" } | { screen: "step"; step: StepId; fromReview: boolean } | { screen: "review" };

const SCALES = [
  { value: "10" as const, label: "Out of 10" },
  { value: "4" as const, label: "Out of 4" },
];

/** The answers a step owns, cleared when the step is skipped. */
const FIELDS: Record<StepId, (keyof ProfileData)[]> = {
  name: ["name"],
  kind: ["kind"],
  degree: ["degree", "degreeOther", "major"],
  year: ["year"],
  cgpa: ["cgpa", "cgpaScale"],
  internships: ["internships", "internshipNote"],
  interests: ["interests"],
  goal: ["goal"],
  currentRole: ["currentRole"],
  experience: ["experience"],
  company: ["company"],
  skills: ["skills"],
  led: ["led"],
  targetRole: ["targetRole"],
};

function ChevronLeft() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M15 5.5L8.5 12l6.5 6.5" />
    </svg>
  );
}

export default function Profile({ initial, onDone, onSkip, savedToAccount = false }: Props) {
  const [draft, setDraft] = useState<ProfileData>(initial ?? {});
  const [at, setAt] = useState<At>(initial?.kind ? { screen: "review" } : { screen: "welcome" });
  const [goingBack, setGoingBack] = useState(false); // slide direction for the next step
  const titleRef = useRef<HTMLHeadingElement>(null);

  const go = (next: At, backwards = false) => {
    setGoingBack(backwards);
    setAt(next);
  };

  const set = (patch: Partial<ProfileData>) => setDraft((d) => ({ ...d, ...patch }));

  const steps = stepsFor(draft);
  // Before a kind is picked, count the full path so the progress doesn't read "2 of 2".
  const total = draft.kind ? steps.length : stepsFor({ ...draft, kind: "student" }).length;
  const atKey = at.screen === "step" ? at.step : at.screen;
  // A privacy fact, shown where the profile is started and where it is committed.
  const storedWhere = savedToAccount ? "Saved to your account." : "Kept in this tab only.";

  // Move focus to the new screen's title so screen readers and keyboards start at the top.
  useEffect(() => {
    titleRef.current?.focus();
  }, [atKey]);

  if (at.screen === "welcome") {
    return (
      <main className="profile daylight">
        <div className="profile__welcome">
          <header className="profile__hero">
            <p className="eyebrow">About a minute</p>
            <h1 className="display-xl profile__hero-title" ref={titleRef} tabIndex={-1}>Tell us about you</h1>
            <p className="lead-lg profile__hero-lead">So Alex asks questions that fit you.</p>
          </header>
          <div className="profile__wave" aria-hidden="true">
            <Ribbon className="profile__ribbon" />
          </div>
          <div className="profile__actions profile__actions--welcome">
            <button type="button" className="pill pill--primary pill--block"
              onClick={() => go({ screen: "step", step: steps[0], fromReview: false })}>
              Create profile
            </button>
            <button type="button" className="profile__skip" onClick={onSkip}>Skip for now</button>
            <p className="profile__stored">{storedWhere}</p>
          </div>
        </div>
      </main>
    );
  }

  if (at.screen === "review") {
    const rows = reviewRows(draft);
    return (
      <main className="profile daylight">
        <div className="profile__inner">
          <div className="profile__bar profile__bar--plain">
            <button type="button" className="profile__back frost" aria-label="Back"
              onClick={() => go({ screen: "step", step: steps[steps.length - 1], fromReview: false }, true)}>
              <ChevronLeft />
            </button>
          </div>
          <div className={`profile__step${goingBack ? " is-back" : ""}`}>
            <header>
              <h1 className="profile__title" ref={titleRef} tabIndex={-1}>Your profile</h1>
            </header>
            <div className="group profile__review">
              {rows.map((r) => (
                <div className="row profile__review-row" key={r.step}>
                  <span className="profile__review-text">
                    <span className="profile__review-label">{r.label}</span>
                    <span className="profile__review-value">{r.value}</span>
                  </span>
                  <button type="button" className="profile__review-edit" aria-label={`Edit ${r.label}`}
                    onClick={() => go({ screen: "step", step: r.step, fromReview: true })}>
                    Edit
                  </button>
                </div>
              ))}
            </div>
            <p className="profile__stored">{storedWhere}</p>
            <div className="profile__actions">
              <button type="button" className="pill pill--primary pill--block" onClick={() => onDone(draft)}>
                Continue to interview
              </button>
            </div>
          </div>
        </div>
      </main>
    );
  }

  const step = at.step;
  const index = Math.max(0, steps.indexOf(step));
  const copy = STEP_COPY[step];
  const error = validate(step, draft);
  const unanswered = step === "kind" && !draft.kind;
  const canContinue = !error && !unanswered;
  const errorId = `err-${step}`;

  const next = () => {
    if (at.fromReview) return go({ screen: "review" });
    const list = stepsFor(draft); // the kind answer may have just changed the path
    const i = list.indexOf(step);
    if (i < 0 || i >= list.length - 1) go({ screen: "review" });
    else go({ screen: "step", step: list[i + 1], fromReview: false });
  };

  const back = () => {
    if (at.fromReview) return go({ screen: "review" }, true);
    if (index === 0) go({ screen: "welcome" }, true);
    else go({ screen: "step", step: steps[index - 1], fromReview: false }, true);
  };

  const skip = () => {
    const cleared: Partial<ProfileData> = {};
    for (const f of FIELDS[step]) cleared[f] = undefined;
    setDraft((d) => ({ ...d, ...cleared }));
    next();
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (canContinue) next();
  };

  const described = error ? errorId : undefined;

  const control = (() => {
    switch (step) {
      case "name":
        return (
          <div className="group">
            <div className="row row--solo">
              <label htmlFor="p-name" className="sr-only">Name</label>
              <input id="p-name" type="text" autoComplete="given-name" placeholder="Your name" maxLength={LIMITS.name}
                value={draft.name ?? ""} onChange={(e) => set({ name: e.target.value })} aria-describedby={described} />
            </div>
          </div>
        );
      case "kind":
        return <ChoiceList label={copy.title} options={KINDS} value={draft.kind} variant="cards"
          onChange={(v) => set({ kind: v })} />;
      case "degree":
        return (
          <>
            <ChoiceList label="Degree" options={DEGREES} value={draft.degree} onChange={(v) => set({ degree: v })} />
            <div className="group">
              {draft.degree === "other" && (
                <div className="row">
                  <label htmlFor="p-degree-other">Degree</label>
                  <input id="p-degree-other" type="text" placeholder="Your degree" maxLength={LIMITS.text}
                    value={draft.degreeOther ?? ""} onChange={(e) => set({ degreeOther: e.target.value })}
                    aria-describedby={described} />
                </div>
              )}
              <div className="row">
                <label htmlFor="p-major">Major</label>
                <input id="p-major" type="text" placeholder="e.g. Computer Science" maxLength={LIMITS.text}
                  value={draft.major ?? ""} onChange={(e) => set({ major: e.target.value })} aria-describedby={described} />
              </div>
            </div>
          </>
        );
      case "year":
        return <ChoiceList label={copy.title} options={YEARS} value={draft.year} onChange={(v) => set({ year: v })} />;
      case "cgpa":
        return (
          <>
            <div className="group">
              <div className="row row--solo">
                <label htmlFor="p-cgpa" className="sr-only">CGPA</label>
                <input id="p-cgpa" type="text" inputMode="decimal" placeholder={`e.g. ${draft.cgpaScale === 4 ? "3.4" : "8.2"}`}
                  maxLength={5} value={draft.cgpa ?? ""} onChange={(e) => set({ cgpa: e.target.value })}
                  aria-invalid={error ? true : undefined} aria-describedby={described} />
              </div>
            </div>
            <Segmented label="CGPA scale" options={SCALES} value={String(draft.cgpaScale ?? 10) as "10" | "4"}
              onChange={(v) => set({ cgpaScale: Number(v) as CgpaScale })} />
          </>
        );
      case "internships":
        return (
          <>
            <ChoiceList label={copy.title} options={INTERNSHIPS} value={draft.internships}
              onChange={(v) => set({ internships: v })} />
            {draft.internships && draft.internships !== "none" && (
              <div className="group">
                <div className="row">
                  <textarea id="p-intern-note" rows={3} maxLength={LIMITS.internshipNote}
                    className="profile__note" aria-label="Where, and what did you work on?"
                    placeholder="Where, and what did you work on? (optional)"
                    value={draft.internshipNote ?? ""} onChange={(e) => set({ internshipNote: e.target.value })}
                    aria-describedby={described} />
                </div>
              </div>
            )}
          </>
        );
      case "interests":
        return <ChipPicker label={copy.title} options={INTEREST_CHIPS} value={draft.interests ?? []}
          max={LIMITS.interests} onChange={(v) => set({ interests: v })} />;
      case "goal":
        return <ChoiceList label={copy.title} options={GOALS} value={draft.goal} onChange={(v) => set({ goal: v })} />;
      case "currentRole":
        return (
          <div className="group">
            <div className="row row--solo">
              <label htmlFor="p-role" className="sr-only">Role</label>
              <input id="p-role" type="text" list="p-role-list" autoComplete="organization-title" placeholder="e.g. Backend Engineer"
                maxLength={LIMITS.text} value={draft.currentRole ?? ""} onChange={(e) => set({ currentRole: e.target.value })}
                aria-describedby={described} />
              <datalist id="p-role-list">
                {ROLE_SUGGESTIONS.map((r) => <option key={r} value={r} />)}
              </datalist>
            </div>
          </div>
        );
      case "experience":
        return <ChoiceList label={copy.title} options={EXPERIENCE} value={draft.experience}
          onChange={(v) => set({ experience: v })} />;
      case "company":
        return (
          <div className="group">
            <div className="row row--solo">
              <label htmlFor="p-company" className="sr-only">Company</label>
              <input id="p-company" type="text" autoComplete="organization" placeholder="Optional" maxLength={LIMITS.text}
                value={draft.company ?? ""} onChange={(e) => set({ company: e.target.value })} aria-describedby={described} />
            </div>
          </div>
        );
      case "skills":
        return <ChipPicker label={copy.title} options={SKILL_CHIPS} value={draft.skills ?? []}
          max={LIMITS.skills} onChange={(v) => set({ skills: v })} />;
      case "led":
        return <ChoiceList label={copy.title} options={LED} value={draft.led} onChange={(v) => set({ led: v })} />;
      case "targetRole":
        return (
          <div className="group">
            <div className="row row--solo">
              <label htmlFor="p-target" className="sr-only">Target role</label>
              <input id="p-target" type="text" list="p-role-list-2" placeholder="Optional" maxLength={LIMITS.text}
                value={draft.targetRole ?? ""} onChange={(e) => set({ targetRole: e.target.value })}
                aria-describedby={described} />
              <datalist id="p-role-list-2">
                {ROLE_SUGGESTIONS.map((r) => <option key={r} value={r} />)}
              </datalist>
            </div>
          </div>
        );
    }
  })();

  return (
    <main className="profile daylight">
      <div className="profile__inner">
        <div className="profile__bar frost">
          <button type="button" className="profile__back" aria-label="Back" onClick={back}>
            <ChevronLeft />
          </button>
          <div className="profile__meter">
            <span className="profile__progress" aria-hidden="true">
              <span className="profile__progress-fill" style={{ width: `${((index + 1) / total) * 100}%` }} />
            </span>
            <span className="profile__count" aria-live="polite">Step {index + 1} of {total}</span>
          </div>
          {isOptional(step) && !at.fromReview ? (
            <button type="button" className="profile__skip" onClick={skip}>Skip</button>
          ) : (
            <span className="profile__skip" aria-hidden="true" />
          )}
        </div>

        <form className={`profile__step${goingBack ? " is-back" : ""}`} key={step} onSubmit={submit} noValidate>
          <header className="profile__head">
            <h1 className="profile__title" ref={titleRef} tabIndex={-1}>{copy.title}</h1>
            {copy.hint && <p className="profile__hint">{copy.hint}</p>}
          </header>
          <div className="profile__body">
            {control}
            {error && (
              <p className="footnote footnote--error" id={errorId} role="alert">{error}</p>
            )}
          </div>
          <div className="profile__actions">
            <button type="submit" className="pill pill--primary pill--block" disabled={!canContinue}>
              {at.fromReview ? "Done" : "Continue"}
            </button>
          </div>
        </form>
      </div>
    </main>
  );
}
