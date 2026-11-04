// Landing: the first daylight screen in a new tab. A hero like Start's, one action, and three quiet cards.
import Icon from "../components/Icon";
import Ribbon from "../components/Ribbon";

type Props = {
  onStart: () => void;
  onSignIn?: () => void; // only when the server has accounts
};

const CARDS = [
  { icon: "mic", title: "Behavioral", line: "Questions for your company, role and level." },
  { icon: "doc", title: "Resume", line: "A deep dive into what you've built." },
  { icon: "checkCircle", title: "Feedback", line: "Clear notes on what to work on next." },
] as const;

export default function Landing({ onStart, onSignIn }: Props) {
  return (
    <main className="page daylight landing-page">
      <div className="landing">
        <header className="landing-hero">
          <p className="eyebrow">Practice out loud</p>
          <h1 className="display-xl landing-hero__title">Interview practice that talks back.</h1>
          <p className="lead-lg landing-hero__lead">30 minutes with Alex, by voice or text, then feedback.</p>
          <div className="landing-hero__actions">
            <button type="button" className="pill pill--primary pill--large" onClick={onStart}>
              Get started
            </button>
            {onSignIn && (
              <button type="button" className="link landing-hero__signin" onClick={onSignIn}>
                Sign in
              </button>
            )}
          </div>
          <Ribbon className="landing-hero__ribbon" />
        </header>

        <ul className="landing-cards" aria-label="What you can practice">
          {CARDS.map((c) => (
            <li key={c.title} className="landing-card frost">
              <span className="landing-card__icon">
                <Icon name={c.icon} size={22} />
              </span>
              <h2 className="landing-card__title">{c.title}</h2>
              <p className="landing-card__line">{c.line}</p>
            </li>
          ))}
        </ul>
      </div>
    </main>
  );
}
