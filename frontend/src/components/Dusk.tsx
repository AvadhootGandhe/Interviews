// Dusk: a full-screen layer that dims the daylight to night while an interview starts.
// Fades back out if starting fails, so the error shows on the card underneath.
export default function Dusk({ active }: { active: boolean }) {
  return <div className={active ? "dusk dusk--on" : "dusk"} aria-hidden="true" />;
}
