// Start: the daylight home. A hero on the left, the frosted setup card on the right (one column on smaller screens).
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { ApiError, api, type Company, type Mode, type ResumeUpload } from "../api";
import { suggestLevel, toStartProfile, type Profile, type StartProfile } from "../profile/profile";
import { initialsFor } from "../account/account";
import Avatar from "../components/Avatar";
import Dusk from "../components/Dusk";
import Icon from "../components/Icon";
import Ribbon from "../components/Ribbon";
import Segmented from "../components/Segmented";
import Switch from "../components/Switch";
import UploadCard from "../components/UploadCard";
import { companyLabel, levelLabel } from "../labels";
import type { SavedSession } from "../session";
import { startInterview } from "../startInterview";
import { micSupported } from "../voice/mic";

type Loaded =
  | { state: "loading" }
  | { state: "error"; message: string }
  | { state: "ready"; list: Company[]; voice: boolean };

/** Everything the review screen needs after a resume was read. */
export type ResumeDraft = {
  name: string;
  company: string;
  companyText: string;
  role: string;
  level: string;
  upload: ResumeUpload;
  fileName: string;
  voiceAvailable: boolean;
  profile: StartProfile | null;
};

export type StartInitial = { name: string; companyText: string; role: string; level: string; mode: Mode };

type Props = {
  onStarted: (s: SavedSession) => void;
  onReview: (draft: ResumeDraft) => void;
  initial?: StartInitial | null;
  profile?: Profile | null;
  onEditProfile?: () => void; // "Add a profile" when there is none yet
  onProfile: () => void; // the circle top-right: opens the profile page
  email?: string | null; // signed in: used for the circle's initials when the profile has no name
  notice?: string | null; // e.g. the profile couldn't be saved to the account
};

const MODES = [
  { value: "behavioral" as const, label: "Behavioral" },
  { value: "resume" as const, label: "Resume" },
];

export default function Start({
  onStarted, onReview, initial, profile = null, onEditProfile, onProfile, email = null, notice = null,
}: Props) {
  const [data, setData] = useState<Loaded>({ state: "loading" });
  const [mode, setMode] = useState<Mode>(initial?.mode ?? "behavioral");
  const [name, setName] = useState(initial?.name ?? profile?.name?.trim() ?? "");
  const [company, setCompany] = useState(initial?.companyText ?? "");
  const [role, setRole] = useState(initial?.role ?? "");
  const [level, setLevel] = useState(initial?.level ?? "");
  const [useVoice, setUseVoice] = useState(true);
  const [upload, setUpload] = useState<{ data: ResumeUpload; fileName: string } | null>(null);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    setData({ state: "loading" });
    api
      .companies()
      .then((r) => setData({ state: "ready", list: r.companies, voice: r.voice }))
      .catch((e: ApiError) => setData({ state: "error", message: e.message }));
  }, []);

  useEffect(load, [load]);

  const list = data.state === "ready" ? data.list : [];
  const voiceAvailable = data.state === "ready" && data.voice && micSupported();

  const match = useMemo(() => {
    const typed = company.trim().toLowerCase();
    return list.find((c) => c.name.toLowerCase() === typed || companyLabel(c.name).toLowerCase() === typed) ?? null;
  }, [list, company]);

  // Role and level are derived, so they are always valid for the chosen company (no extra render).
  const roleName = match?.roles.some((r) => r.name === role) ? role : (match?.roles[0]?.name ?? "");
  const roleObj = match?.roles.find((r) => r.name === roleName) ?? null;
  const levels = roleObj?.levels ?? [];
  const suggested = suggestLevel(profile, levels); // from the profile, when the user hasn't picked a level
  const levelName = levels.includes(level)
    ? level
    : suggested && levels.includes(suggested)
      ? suggested
      : levels.includes("SDE-1")
        ? "SDE-1"
        : (levels[0] ?? "");
  const startProfile = profile ? toStartProfile(profile) : null;

  const formReady = name.trim().length > 0 && match !== null && roleObj !== null && levelName !== "" && !starting;
  const canSubmit = formReady && (mode === "behavioral" || upload !== null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!canSubmit || !match) return;
    if (mode === "resume" && upload) {
      onReview({
        name: name.trim(), company: match.name, companyText: company, role: roleName, level: levelName,
        upload: upload.data, fileName: upload.fileName, voiceAvailable, profile: startProfile,
      });
      return;
    }
    setStarting(true);
    setError(null);
    try {
      const session = await startInterview(
        { name: name.trim(), company: match.name, role: roleName, level: levelName, mode: "behavioral", profile: startProfile },
        voiceAvailable && useVoice,
      );
      onStarted(session);
    } catch (err) {
      setError((err as ApiError).message);
      setStarting(false);
    }
  };

  const typedButNoMatch = company.trim() !== "" && match === null;

  return (
    <main className="page daylight start-page">
      <Dusk active={starting} />
      <nav className="start-bar start-bar--avatar" aria-label="Account">
        <button type="button" className="avatar-button" onClick={onProfile}
          aria-label={profile?.name?.trim() ? `Your profile, ${profile.name.trim()}` : "Your profile"}>
          <Avatar initials={initialsFor(profile?.name, email)} />
        </button>
      </nav>
      <div className="start start--split">
        <header className="start-hero">
          <p className="eyebrow">Practice out loud</p>
          <h1 className="display-xl start-hero__title">Your next interview, rehearsed.</h1>
          <p className="lead-lg start-hero__lead">
            {mode === "resume" ? "30 minutes on your resume, then feedback." : "30 minutes of behavioral questions, then feedback."}
          </p>
          <Ribbon className="start-hero__ribbon" />
        </header>

        <form className="start__form start-card frost" onSubmit={submit} noValidate>
          {notice && (
            <p className="footnote footnote--error" role="alert">
              {notice}
            </p>
          )}
          {!profile && onEditProfile && (
            <p className="footnote">
              <button type="button" className="link" onClick={onEditProfile}>
                Add a profile
              </button>{" "}
              to tailor questions.
            </p>
          )}

          <Segmented label="Interview type" options={MODES} value={mode} onChange={setMode} />

          <div className="group">
            <div className="row">
              <label htmlFor="name">Name</label>
              <input
                id="name"
                type="text"
                autoComplete="given-name"
                placeholder="Your name"
                maxLength={80}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <div className="row">
              <label htmlFor="company">Company</label>
              <input
                id="company"
                type="text"
                list="company-list"
                autoComplete="off"
                placeholder={data.state === "loading" ? "Loading…" : "Search, or General"}
                disabled={data.state !== "ready"}
                value={company}
                onChange={(e) => setCompany(e.target.value)}
                aria-describedby={typedButNoMatch ? "company-hint" : undefined}
              />
              <datalist id="company-list">
                {list.map((c) => (
                  <option key={c.name} value={companyLabel(c.name)} />
                ))}
              </datalist>
            </div>
            <div className="row">
              <label htmlFor="role">Role</label>
              <span className="select">
                <select id="role" value={roleName} disabled={!match} onChange={(e) => setRole(e.target.value)}>
                  {!match && <option value="">Choose company</option>}
                  {match?.roles.map((r) => (
                    <option key={r.name} value={r.name}>
                      {r.title}
                    </option>
                  ))}
                </select>
                <Icon name="chevronUpDown" size={16} />
              </span>
            </div>
            <div className="row">
              <label htmlFor="level">Level</label>
              <span className="select">
                <select id="level" value={levelName} disabled={!roleObj} onChange={(e) => setLevel(e.target.value)}>
                  {!roleObj && <option value="">Choose role</option>}
                  {roleObj?.levels.map((l) => (
                    <option key={l} value={l}>
                      {levelLabel(l)}
                    </option>
                  ))}
                </select>
                <Icon name="chevronUpDown" size={16} />
              </span>
            </div>
          </div>
          {typedButNoMatch && (
            <p className="footnote" id="company-hint">
              Choose a company from the list.
            </p>
          )}

          {mode === "resume" ? (
            <>
              <UploadCard
                onParsed={(data, fileName) => setUpload({ data, fileName })}
                onCleared={() => setUpload(null)}
                initialName={upload?.fileName}
                initialCount={upload?.data.resume.items.length}
              />
              <p className="footnote">Contact details are removed. Never saved.</p>
            </>
          ) : (
            voiceAvailable && (
              <>
                <div className="group">
                  <div className="row">
                    <label htmlFor="voice">Voice</label>
                    <Switch id="voice" checked={useVoice} onChange={setUseVoice} label="Voice interview" />
                  </div>
                </div>
                {useVoice && <p className="footnote">Your browser will ask for the microphone.</p>}
              </>
            )
          )}

          {data.state === "error" && (
            <p className="footnote footnote--error" role="alert">
              {data.message}{" "}
              <button type="button" className="link" onClick={load}>
                Try again
              </button>
            </p>
          )}
          {error && (
            <p className="footnote footnote--error" role="alert">
              {error}
            </p>
          )}

          <button type="submit" className="pill pill--primary pill--block" disabled={!canSubmit}>
            {starting ? "Starting…" : mode === "resume" ? "Review resume" : "Start interview"}
          </button>
        </form>
      </div>
    </main>
  );
}
