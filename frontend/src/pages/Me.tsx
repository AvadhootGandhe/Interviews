// Profile page, opened from the circle on the home screen: who you are, your answers,
// past interviews, and account actions. Editing reuses the profile flow.
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { displayName, initialsFor } from "../account/account";
import Avatar from "../components/Avatar";
import ConfirmDialog from "../components/ConfirmDialog";
import Icon from "../components/Icon";
import { reviewRows, type Profile } from "../profile/profile";

type Props = {
  profile: Profile | null;
  email: string | null; // signed in
  onBack: () => void;
  onEdit: () => void; // opens the profile flow (review screen when a profile exists)
  onHistory?: () => void; // signed in only
  onSignOut?: (everywhere?: boolean) => void; // signed in only; everywhere ends every device's sign-in
  onSignIn?: () => void; // a guest on a server with accounts
  onRemove?: () => void; // guests: forget the profile in this tab
};

export default function Me({ profile, email, onBack, onEdit, onHistory, onSignOut, onSignIn, onRemove }: Props) {
  const titleRef = useRef<HTMLHeadingElement>(null);
  const [count, setCount] = useState<number | null>(null);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [confirmAll, setConfirmAll] = useState(false);

  useEffect(() => {
    titleRef.current?.focus();
  }, []);

  // The number next to "Past interviews". If it can't load, the row still works without it.
  useEffect(() => {
    if (!onHistory) return;
    let live = true;
    api
      .interviews()
      .then((r) => live && setCount(r.interviews.length))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [onHistory]);

  const rows = profile?.kind ? reviewRows(profile) : [];
  const name = profile?.name;
  const storedWhere = email ? "Saved to your account." : "Kept in this tab only.";

  return (
    <main className="daylight me-page">
      <div className="me">
        <nav className="me__nav">
          <button type="button" className="me__back frost" aria-label="Back" onClick={onBack}>
            <Icon name="chevronLeft" size={20} />
          </button>
        </nav>

        <header className="me__header">
          <Avatar initials={initialsFor(name, email)} size="lg" />
          <h1 className="me__name" ref={titleRef} tabIndex={-1}>
            {displayName(name)}
          </h1>
          <p className="me__sub">{email ?? "Guest"}</p>
        </header>

        <section className="me__section" aria-labelledby="me-about">
          <h2 className="me__heading" id="me-about">Your details</h2>
          <div className="group me__list">
            {rows.length > 0 ? (
              <>
                {rows.map((r) => (
                  <button type="button" className="row me__row" key={r.step} onClick={onEdit}
                    aria-label={`${r.label}: ${r.value}. Edit`}>
                    <span className="me__row-text">
                      <span className="me__row-label">{r.label}</span>
                      <span className="me__row-value">{r.value}</span>
                    </span>
                    <Icon name="chevronRight" size={18} />
                  </button>
                ))}
                <button type="button" className="row me__row me__row--action" onClick={onEdit}>
                  <span className="me__row-title">Edit profile</span>
                </button>
              </>
            ) : (
              <button type="button" className="row me__row me__row--action" onClick={onEdit}>
                <span className="me__row-title">Create profile</span>
                <Icon name="chevronRight" size={18} />
              </button>
            )}
          </div>
          <p className="me__foot">{storedWhere}</p>
        </section>

        {onHistory && (
          <section className="me__section" aria-label="Interviews">
            <div className="group me__list">
              <button type="button" className="row me__row" onClick={onHistory}>
                <span className="me__row-title">Past interviews</span>
                {count !== null && <span className="me__row-count">{count}</span>}
                <Icon name="chevronRight" size={18} />
              </button>
            </div>
          </section>
        )}

        {(onSignOut || onSignIn || (onRemove && profile)) && (
          <section className="me__section" aria-label="Account">
            <div className="group me__list">
              {onSignIn && (
                <button type="button" className="row me__row me__row--action" onClick={onSignIn}>
                  <span className="me__row-title">Sign in or create account</span>
                </button>
              )}
              {onRemove && profile && (
                <button type="button" className="row me__row me__row--danger" onClick={() => setConfirmRemove(true)}>
                  <span className="me__row-title">Remove profile</span>
                </button>
              )}
              {onSignOut && (
                <button type="button" className="row me__row me__row--danger" onClick={() => onSignOut()}>
                  <span className="me__row-title">Sign out</span>
                </button>
              )}
              {onSignOut && (
                <button type="button" className="row me__row me__row--danger" onClick={() => setConfirmAll(true)}>
                  <span className="me__row-title">Sign out on all devices</span>
                </button>
              )}
            </div>
          </section>
        )}
      </div>

      <ConfirmDialog
        open={confirmRemove}
        title="Remove your profile?"
        message="Your answers in this tab are cleared."
        cancelLabel="Keep"
        confirmLabel="Remove"
        onCancel={() => setConfirmRemove(false)}
        onConfirm={() => {
          setConfirmRemove(false);
          onRemove?.();
        }}
      />

      <ConfirmDialog
        open={confirmAll}
        title="Sign out on all devices?"
        message="You'll need to sign in again everywhere."
        cancelLabel="Cancel"
        confirmLabel="Sign out"
        onCancel={() => setConfirmAll(false)}
        onConfirm={() => {
          setConfirmAll(false);
          onSignOut?.(true);
        }}
      />
    </main>
  );
}
