// Resume review: pick which resume items Alex covers, the question mix and voice, then start. Daylight + frosted lists.
import { useMemo, useState } from "react";
import type { ApiError, Mix, ResumeItem, ResumeKind } from "../api";
import Dusk from "../components/Dusk";
import Icon from "../components/Icon";
import Segmented from "../components/Segmented";
import Switch from "../components/Switch";
import type { SavedSession } from "../session";
import { startInterview } from "../startInterview";
import type { ResumeDraft } from "./Start";

const SECTIONS: { kind: ResumeKind; title: string; preselect: boolean }[] = [
  { kind: "experience", title: "Experience", preselect: true },
  { kind: "project", title: "Projects", preselect: true },
  { kind: "leadership", title: "Leadership", preselect: true },
  { kind: "education", title: "Education", preselect: false },
  { kind: "achievement", title: "Achievements", preselect: false },
];
const PRESELECT = new Set(SECTIONS.filter((s) => s.preselect).map((s) => s.kind));
const MIXES: { value: Mix; label: string }[] = [
  { value: "technical", label: "More technical" },
  { value: "balanced", label: "Balanced" },
  { value: "behavioral", label: "More behavioral" },
];

type Props = { draft: ResumeDraft; onBack: () => void; onStarted: (s: SavedSession) => void };

export default function ResumeReview({ draft, onBack, onStarted }: Props) {
  const { resume, resume_id } = draft.upload;
  const [selected, setSelected] = useState<Set<string>>(
    () => new Set(resume.items.filter((i) => PRESELECT.has(i.kind)).map((i) => i.id)),
  );
  const [mix, setMix] = useState<Mix>("balanced");
  const [useVoice, setUseVoice] = useState(true);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const bySection = useMemo(
    () => SECTIONS.map((s) => ({ ...s, items: resume.items.filter((i) => i.kind === s.kind) })).filter((s) => s.items.length),
    [resume.items],
  );

  const toggle = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const start = async () => {
    if (!selected.size || starting) return;
    setStarting(true);
    setError(null);
    try {
      const session = await startInterview(
        {
          name: draft.name, company: draft.company, role: draft.role, level: draft.level,
          mode: "resume", resume_id, resume, mix, profile: draft.profile,
          item_ids: resume.items.filter((i) => selected.has(i.id)).map((i) => i.id), // resume order
        },
        draft.voiceAvailable && useVoice,
      );
      onStarted(session);
    } catch (e) {
      setError((e as ApiError).message);
      setStarting(false);
    }
  };

  return (
    <main className="page daylight review-page">
      <Dusk active={starting} />
      <div className="start review">
        <header className="review__hero">
          <p className="eyebrow">Your resume</p>
          <h1 className="display">Pick what to discuss</h1>
          <p className="lead">{resume.headline || draft.fileName}</p>
        </header>

        {bySection.map((section) => (
          <section key={section.kind} className="review__section" aria-labelledby={`sec-${section.kind}`}>
            <h2 className="review__heading" id={`sec-${section.kind}`}>
              {section.title}
            </h2>
            <div className="group">
              {section.items.map((item) => (
                <Pick key={item.id} item={item} checked={selected.has(item.id)} onToggle={() => toggle(item.id)} />
              ))}
            </div>
          </section>
        ))}

        {resume.skills.length > 0 && <p className="footnote">Skills: {resume.skills.join(", ")}</p>}

        <div className="review__controls frost">
          <p className="footnote review__count" role="status">
            {selected.size} selected · about 4 fit in 30 minutes
          </p>
          <Segmented label="Question mix" options={MIXES} value={mix} onChange={setMix} />
          {draft.voiceAvailable && (
            <div className="group">
              <div className="row">
                <label htmlFor="voice">Voice</label>
                <Switch id="voice" checked={useVoice} onChange={setUseVoice} label="Voice interview" />
              </div>
            </div>
          )}
          {error && (
            <p className="footnote footnote--error" role="alert">
              {error}
            </p>
          )}
          <button type="button" className="pill pill--primary pill--block" disabled={!selected.size || starting} onClick={() => void start()}>
            {starting ? "Starting…" : "Start interview"}
          </button>
          <button type="button" className="link review__back" onClick={onBack}>
            Use a different resume
          </button>
        </div>
      </div>
    </main>
  );
}

function Pick({ item, checked, onToggle }: { item: ResumeItem; checked: boolean; onToggle: () => void }) {
  const meta = [item.organization, item.period].filter(Boolean).join(" · ");
  return (
    <button type="button" role="checkbox" aria-checked={checked} className="pick" onClick={onToggle}>
      <span className={`pick__check${checked ? " is-on" : ""}`} aria-hidden="true">
        {checked && <Icon name="check" size={14} />}
      </span>
      <span className="pick__text">
        <span className="pick__title">{item.title}</span>
        {meta && <span className="pick__meta">{meta}</span>}
        {item.technologies.length > 0 && <span className="pick__tech">{item.technologies.join(", ")}</span>}
      </span>
    </button>
  );
}
