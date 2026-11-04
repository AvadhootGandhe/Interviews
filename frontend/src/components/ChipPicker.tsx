// Multi-select chips: toggle pills (aria-pressed) with a limit, plus "Add your own".
import { useId, useState, type KeyboardEvent } from "react";

type Props = {
  label: string;
  options: string[];
  value: string[];
  onChange: (v: string[]) => void;
  max: number;
};

const MAX_CHIP = 80;

export default function ChipPicker({ label, options, value, onChange, max }: Props) {
  const [draft, setDraft] = useState("");
  const noteId = useId();
  const full = value.length >= max;
  const has = (c: string) => value.some((v) => v.toLowerCase() === c.toLowerCase());
  // Custom chips the user added stay visible as options.
  const all = [...options, ...value.filter((v) => !options.some((o) => o.toLowerCase() === v.toLowerCase()))];

  const toggle = (c: string) => {
    if (has(c)) onChange(value.filter((v) => v.toLowerCase() !== c.toLowerCase()));
    else if (!full) onChange([...value, c]);
  };

  const add = () => {
    const c = draft.trim().replace(/\s+/g, " ").slice(0, MAX_CHIP).trim();
    if (!c) return;
    const known = options.find((o) => o.toLowerCase() === c.toLowerCase()) ?? c;
    if (!has(known) && !full) onChange([...value, known]);
    setDraft("");
  };

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key !== "Enter") return;
    e.preventDefault(); // Enter adds a chip here; it must not submit the step
    add();
  };

  return (
    <div className="chips-field">
      <div className="chips" role="group" aria-label={label} aria-describedby={noteId}>
        {all.map((c) => {
          const on = has(c);
          return (
            <button
              key={c}
              type="button"
              className="pick-chip"
              aria-pressed={on}
              disabled={!on && full}
              onClick={() => toggle(c)}
            >
              {c}
            </button>
          );
        })}
      </div>
      <div className="group">
        <div className="row">
          <label htmlFor={`${noteId}-add`}>Add more</label>
          <input
            id={`${noteId}-add`}
            type="text"
            autoComplete="off"
            placeholder={full ? "Limit reached" : "Type and press Enter"}
            maxLength={MAX_CHIP}
            disabled={full}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKeyDown}
            onBlur={add}
          />
        </div>
      </div>
      <p className="footnote" id={noteId} aria-live="polite">
        {full ? `You can pick up to ${max}.` : `${value.length} of ${max} picked.`}
      </p>
    </div>
  );
}
