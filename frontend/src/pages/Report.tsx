// Feedback: four pillar cards, the interview path and skills to improve.
// Live after an interview (fetched), or read-only for a saved one from Past interviews (preloaded, no model call).
import { useCallback, useEffect, useState } from "react";
import { api, type ApiError, type Journey, type Report as ReportData, type SavedInterview } from "../api";
import Icon from "../components/Icon";
import JourneyGraph from "../components/JourneyGraph";
import { formatWhen } from "../history/history";
import { companyShort, levelLabel } from "../labels";
import type { SavedSession } from "../session";

const PILLARS: { key: string; name: string; hint: string }[] = [
  { key: "trustworthiness", name: "Trustworthiness", hint: "Genuine, first-hand, consistent" },
  { key: "clarity", name: "Clarity", hint: "Structured and to the point" },
  { key: "correctness", name: "Correctness", hint: "Accurate answers" },
  { key: "depth", name: "Depth", hint: "Reasoning, trade-offs, edge cases" },
];

type State =
  | { state: "loading" }
  | { state: "error"; message: string }
  | { state: "ready"; report: ReportData }
  | { state: "none" }; // a saved interview with no feedback

/** Live: `session` (fetches the report and path). Saved: `saved` (shown as stored; `onReset` goes back).
 * `onHome` goes straight to the home screen from either. */
type Props = { onReset: () => void; onHome: () => void } & ({ session: SavedSession; saved?: undefined } | { saved: SavedInterview; session?: undefined });

const pathOf = (j: Journey | null | undefined): Journey | null => (j && j.nodes.length ? j : null);

export default function Report({ session, saved, onReset, onHome }: Props) {
  const [view, setView] = useState<State>(() =>
    saved ? (saved.report ? { state: "ready", report: saved.report } : { state: "none" }) : { state: "loading" },
  );
  // The path map is extra: while loading it shows a quiet placeholder; if it fails, it is left out.
  const [path, setPath] = useState<Journey | "loading" | null>(() => (saved ? pathOf(saved.journey) : "loading"));
  const sessionId = session?.sessionId;

  useEffect(() => {
    if (!sessionId) return;
    let live = true;
    api
      .journey(sessionId)
      .then((j) => live && setPath(pathOf(j)))
      .catch(() => live && setPath(null));
    return () => {
      live = false;
    };
  }, [sessionId]);

  const load = useCallback(() => {
    if (!sessionId) return;
    setView({ state: "loading" });
    api
      .report(sessionId)
      .then((report) => setView({ state: "ready", report }))
      .catch((e: ApiError) => setView({ state: "error", message: e.message }));
  }, [sessionId]);

  useEffect(load, [load]);

  const name = saved ? saved.candidate_name : session.name;
  const meta = (
    saved
      ? [name, companyShort(saved.company), saved.role_title, levelLabel(saved.level), formatWhen(saved.started_at)]
      : [name, companyShort(session.company), session.roleTitle ?? session.role, levelLabel(session.level)]
  )
    .filter(Boolean)
    .join(" · ");
  const endReason = saved ? saved.end_reason : session.endReason;
  const doneLabel = saved ? "Back to past interviews" : "Start new interview";

  return (
    <main className="page">
      <div className="report">
        <nav className="history__nav report__nav">
          <button type="button" className="history__back" onClick={saved ? onReset : onHome}>
            <Icon name="chevronLeft" size={20} />
            {saved ? "Past interviews" : "Home"}
          </button>
          {saved && (
            <button type="button" className="history__back report__home" onClick={onHome}>
              Home
            </button>
          )}
        </nav>
        <header>
          <h1 className="title">Your feedback</h1>
          <p className="lead">{meta}</p>
          {endReason === "conduct" && (
            <p className="report__ended">
              <Icon name="exclamationCircle" size={18} />
              This interview was ended early after repeated off-topic or disrespectful replies.
            </p>
          )}
        </header>

        {view.state === "loading" && (
          <div aria-busy="true">
            <p className="footnote report__status" role="status">
              Writing your feedback…
            </p>
            <div className="cards">
              {PILLARS.map((p) => (
                <div className="card card--skeleton" key={p.key}>
                  <div className="skeleton skeleton--title" />
                  <div className="skeleton skeleton--line" />
                  <div className="skeleton skeleton--line skeleton--short" />
                </div>
              ))}
            </div>
          </div>
        )}

        {view.state === "error" && (
          <p className="footnote footnote--error report__status" role="alert">
            {view.message}{" "}
            <button type="button" className="link" onClick={load}>
              Try again
            </button>
          </p>
        )}

        {view.state === "none" && (
          <>
            <div className="report__none">
              <h2 className="card__name">Feedback wasn't generated for this interview</h2>
              <p className="card__reason">It may have ended before there were answers to look at. Your next interview will have feedback.</p>
            </div>
            {path && path !== "loading" && (
              <section className="path" aria-labelledby="path-title">
                <h2 className="section-title" id="path-title">
                  Your interview path
                </h2>
                <JourneyGraph nodes={path.nodes} name={name} />
              </section>
            )}
            <button type="button" className="pill pill--primary pill--large" onClick={onReset}>
              {doneLabel}
            </button>
          </>
        )}

        {view.state === "ready" && (
          <>
            <section className="cards" aria-label="How you did">
              {PILLARS.map((p) => {
                const item = view.report.pillars[p.key];
                if (!item) return null;
                return (
                  <article className="card" key={p.key}>
                    <div className="card__head">
                      <h2 className="card__name">{p.name}</h2>
                      {item.judged === false ? (
                        <span className="state state--none">Not enough to judge</span>
                      ) : (
                        <span className={`state ${item.lacked ? "state--lack" : "state--ok"}`}>
                          <Icon name={item.lacked ? "exclamationCircle" : "checkCircle"} size={18} />
                          {item.lacked ? "Needs work" : "Went well"}
                        </span>
                      )}
                    </div>
                    <p className="card__hint">{p.hint}</p>
                    <p className="card__reason">{item.reason}</p>
                  </article>
                );
              })}
            </section>

            {path !== null && (
              <section className="path" aria-labelledby="path-title">
                <h2 className="section-title" id="path-title">
                  Your interview path
                </h2>
                {path === "loading" ? (
                  <div className="journey journey--loading" aria-busy="true">
                    <div className="skeleton skeleton--line" />
                    <div className="skeleton skeleton--line" />
                    <div className="skeleton skeleton--line" />
                  </div>
                ) : (
                  <JourneyGraph nodes={path.nodes} name={name} />
                )}
              </section>
            )}

            <section className="topics" aria-labelledby="topics-title">
              <h2 className="section-title" id="topics-title">
                Skills to improve
              </h2>
              {view.report.topics_to_improve.length > 0 ? (
                <ul className="list">
                  {view.report.topics_to_improve.map((t) => (
                    <li key={t}>{t}</li>
                  ))}
                </ul>
              ) : (
                <p className="footnote">No specific skills stood out.</p>
              )}
            </section>

            <button type="button" className="pill pill--primary pill--large" onClick={onReset}>
              {doneLabel}
            </button>
          </>
        )}
      </div>
    </main>
  );
}
