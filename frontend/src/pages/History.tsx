// Past interviews: the signed-in user's saved interviews as frosted month lists, newest first.
// Tapping a row loads the saved feedback (no model call) and opens it read-only.
import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, api, type InterviewSummary, type SavedInterview } from "../api";
import Icon from "../components/Icon";
import { formatWhen, groupByMonth, modeLabel } from "../history/history";
import { companyShort, levelLabel } from "../labels";

type Props = { onBack: () => void; onOpen: (saved: SavedInterview) => void };

type Loaded =
  | { state: "loading" }
  | { state: "error"; message: string }
  | { state: "ready"; list: InterviewSummary[] };

export default function History({ onBack, onOpen }: Props) {
  const [data, setData] = useState<Loaded>({ state: "loading" });
  const [opening, setOpening] = useState<string | null>(null);
  const [openError, setOpenError] = useState<string | null>(null);

  const load = useCallback(() => {
    setData({ state: "loading" });
    api
      .interviews()
      .then((r) => setData({ state: "ready", list: r.interviews }))
      .catch((e: ApiError) => setData({ state: "error", message: e.message }));
  }, []);

  useEffect(load, [load]);

  const groups = useMemo(() => (data.state === "ready" ? groupByMonth(data.list) : []), [data]);

  const open = async (id: string) => {
    if (opening) return;
    setOpening(id);
    setOpenError(null);
    try {
      onOpen(await api.interview(id));
    } catch (e) {
      setOpenError((e as ApiError).message);
      setOpening(null);
    }
  };

  return (
    <main className="daylight history-page">
      <div className="history">
        <nav className="history__nav">
          <button type="button" className="history__back" onClick={onBack}>
            <Icon name="chevronLeft" size={20} />
            Back
          </button>
        </nav>
        <header>
          <h1 className="history__title-main">Past interviews</h1>
        </header>

        {data.state === "loading" && (
          <div className="history__group" aria-busy="true">
            <p className="sr-only" role="status">
              Loading your interviews…
            </p>
            <div className="history__list frost">
              {[0, 1, 2].map((i) => (
                <div className="history__row history__row--skeleton" key={i}>
                  <div className="skeleton skeleton--line" />
                  <div className="skeleton skeleton--line skeleton--short" />
                </div>
              ))}
            </div>
          </div>
        )}

        {data.state === "error" && (
          <p className="footnote footnote--error history__status" role="alert">
            {data.message}{" "}
            <button type="button" className="link" onClick={load}>
              Try again
            </button>
          </p>
        )}

        {data.state === "ready" && data.list.length === 0 && (
          <div className="history__empty frost">
            <span className="history__empty-icon">
              <Icon name="clock" size={28} />
            </span>
            <h2 className="history__empty-title">No interviews yet</h2>
            <p className="history__empty-text">Finished interviews show up here.</p>
            <button type="button" className="pill pill--primary" onClick={onBack}>
              Start an interview
            </button>
          </div>
        )}

        {openError && (
          <p className="footnote footnote--error history__status" role="alert">
            {openError}
          </p>
        )}

        {groups.map((g) => (
          <section className="history__group" key={g.key} aria-labelledby={`history-${g.key}`}>
            <h2 className="history__heading" id={`history-${g.key}`}>
              {g.title}
            </h2>
            <ul className="history__list frost">
              {g.rows.map((r) => {
                const when = formatWhen(r.started_at);
                const busy = opening === r.session_id;
                return (
                  <li key={r.session_id}>
                    <button
                      type="button"
                      className="history__row"
                      onClick={() => open(r.session_id)}
                      disabled={opening !== null && !busy}
                      aria-busy={busy || undefined}
                    >
                      <span className="history__text">
                        <span className="history__title">{r.role_title}</span>
                        <span className="history__meta">
                          {[companyShort(r.company), levelLabel(r.level), modeLabel(r.mode)].join(" · ")}
                        </span>
                      </span>
                      <span className="history__side">
                        {when && <span className="history__when">{when}</span>}
                        {!r.done && <span className="history__tag">Not finished</span>}
                      </span>
                      <span className="history__chevron">
                        {busy ? <span className="history__spinner" aria-label="Opening" role="img" /> : <Icon name="chevronRight" size={18} />}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </div>
    </main>
  );
}
