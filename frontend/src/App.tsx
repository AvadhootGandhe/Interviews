// The app's screens: (Landing, first visit in a tab) → (Account) → (Profile) → Start → (ResumeReview) → Interview → Report,
// plus Past interviews for signed-in users. Guests keep the profile in this tab; signed-in users on the server.
import { useCallback, useEffect, useState } from "react";
import { api, type ApiError, type SavedInterview, type User } from "./api";
import { loadGuest, saveGuest, type AuthMode } from "./auth/auth";
import { loadLanded, saveLanded } from "./landing/landing";
import Account from "./pages/Account";
import History from "./pages/History";
import Interview from "./pages/Interview";
import Landing from "./pages/Landing";
import Me from "./pages/Me";
import Profile from "./pages/Profile";
import Report from "./pages/Report";
import ResumeReview from "./pages/ResumeReview";
import Start, { type ResumeDraft, type StartInitial } from "./pages/Start";
import { clearProfile, loadProfile, sanitizeProfile, saveProfile, type ProfileState } from "./profile/profile";
import { clearSession, loadSession, saveSession, type SavedSession } from "./session";

// What the server supports, and who is signed in. Accounts are off when the server has no database.
type Boot = { state: "loading" } | { state: "ready"; accounts: boolean };

export default function App() {
  const [session, setSession] = useState<SavedSession | null>(loadSession);
  const [review, setReview] = useState<ResumeDraft | null>(null); // resume mode: between upload and start
  const [back, setBack] = useState<StartInitial | null>(null); // form values when returning to Start
  const [profile, setProfile] = useState<ProfileState | null>(loadProfile); // null = not decided yet
  const [editingProfile, setEditingProfile] = useState(false);

  const [boot, setBoot] = useState<Boot>({ state: "loading" });
  const [user, setUser] = useState<User | null>(null);
  const [guest, setGuest] = useState(loadGuest); // chose "Continue as guest" in this tab
  const [landed, setLanded] = useState(loadLanded); // moved past the landing page in this tab
  const [accountMode, setAccountMode] = useState<AuthMode>("login");
  const [profileLoading, setProfileLoading] = useState(false); // signed in: fetching the saved profile
  const [notice, setNotice] = useState<string | null>(null);
  const [screen, setScreen] = useState<"start" | "me" | "history">("start");
  const [saved, setSaved] = useState<SavedInterview | null>(null); // a past interview being read

  const loadAccountProfile = useCallback(() => {
    setProfileLoading(true);
    api
      .getProfile()
      .then((r) => {
        const p = sanitizeProfile(r.profile);
        setProfile(p ? { status: "done", profile: p } : null);
      })
      .catch((e: ApiError) => {
        setProfile({ status: "skipped" });
        setNotice(`Your saved profile couldn't be loaded. ${e.message}`);
      })
      .finally(() => setProfileLoading(false));
  }, []);

  useEffect(() => {
    let live = true;
    Promise.allSettled([api.companies(), api.me()]).then(([companies, me]) => {
      if (!live) return;
      const accounts = companies.status === "fulfilled" && companies.value.accounts === true;
      const current = accounts && me.status === "fulfilled" ? me.value.user : null;
      setBoot({ state: "ready", accounts });
      if (current) {
        setUser(current);
        loadAccountProfile();
      }
    });
    return () => {
      live = false;
    };
  }, [loadAccountProfile]);

  const decideProfile = (next: ProfileState) => {
    setProfile(next);
    setEditingProfile(false);
    if (!user) {
      saveProfile(next);
      return;
    }
    if (next.status !== "done") return; // a skip is not saved to the account
    setNotice(null);
    api.putProfile(next.profile).catch((e: ApiError) => setNotice(`Your profile couldn't be saved to your account. ${e.message}`));
  };

  const signedIn = (u: User) => {
    setUser(u);
    setNotice(null);
    setProfile(null);
    loadAccountProfile();
  };

  const continueAsGuest = () => {
    saveGuest(true);
    setGuest(true);
    setProfile(loadProfile());
  };

  const signOut = (everywhere = false) => {
    (everywhere ? api.logoutAll() : api.logout()).catch(() => {
      /* the cookie expires on its own; the screen still signs out */
    });
    setUser(null);
    setProfile(null);
    setNotice(null);
    setScreen("start");
    setSaved(null);
    setBack(null);
    setEditingProfile(false);
  };

  const signInFromGuest = () => {
    saveGuest(false);
    setGuest(false);
    setScreen("start");
  };

  useEffect(() => {
    if (session) saveSession(session);
    else clearSession();
  }, [session]);

  const update = useCallback((fn: (s: SavedSession) => SavedSession) => {
    setSession((prev) => (prev ? fn(prev) : prev));
  }, []);

  if (!session) {
    if (boot.state === "loading" || profileLoading) {
      return (
        <main className="page app-loading" aria-busy="true">
          <p className="sr-only" role="status">
            Loading…
          </p>
        </main>
      );
    }
    if (!user && !landed) {
      const leave = (mode: AuthMode) => {
        saveLanded();
        setLanded(true);
        setAccountMode(mode);
      };
      return <Landing onStart={() => leave("signup")} onSignIn={boot.accounts ? () => leave("login") : undefined} />;
    }
    if (boot.accounts && !user && !guest) {
      return <Account initialMode={accountMode} onSignedIn={signedIn} onGuest={continueAsGuest} />;
    }
    if (review) {
      return (
        <ResumeReview
          draft={review}
          onBack={() => {
            setBack({ name: review.name, companyText: review.companyText, role: review.role, level: review.level, mode: "resume" });
            setReview(null);
          }}
          onStarted={(s) => {
            setReview(null);
            setSession(s);
          }}
        />
      );
    }
    if (user && screen === "history") {
      if (saved) return <Report saved={saved} onReset={() => setSaved(null)} onHome={() => { setSaved(null); setScreen("start"); }} />;
      return <History onBack={() => setScreen("me")} onOpen={setSaved} />;
    }
    const current = profile?.status === "done" ? profile.profile : null;
    if (profile === null || editingProfile) {
      return (
        <Profile
          initial={current}
          onDone={(p) => decideProfile({ status: "done", profile: p })}
          onSkip={() => decideProfile(current ? { status: "done", profile: current } : { status: "skipped" })}
          savedToAccount={user !== null}
        />
      );
    }
    const removeGuestProfile = () => {
      clearProfile();
      decideProfile({ status: "skipped" });
    };
    if (screen === "me") {
      return (
        <Me
          profile={current}
          email={user?.email ?? null}
          onBack={() => setScreen("start")}
          onEdit={() => setEditingProfile(true)} // after Done or Skip, this page shows again
          onHistory={user ? () => setScreen("history") : undefined}
          onSignOut={user ? signOut : undefined}
          onSignIn={boot.accounts && !user ? signInFromGuest : undefined}
          onRemove={user ? undefined : removeGuestProfile} // signed in: the saved profile can be edited, not removed
        />
      );
    }
    return (
      <Start
        initial={back}
        profile={current}
        onEditProfile={() => setEditingProfile(true)}
        onProfile={() => setScreen("me")}
        email={user?.email ?? null}
        notice={notice}
        onStarted={setSession}
        onReview={setReview}
      />
    );
  }
  if (session.view === "report") return <Report session={session} onReset={() => setSession(null)} onHome={() => setSession(null)} />;
  return <Interview session={session} update={update} onLeave={() => setSession(null)} />;
}
