// Single choice as a real radio group: frosted option tiles (or two large cards) with a trailing
// ring that fills with a check when picked, so the choice never relies on colour alone. Arrow keys move the choice; Enter or Space picks.
import type { KeyboardEvent } from "react";
import type { Option } from "../profile/profile";
import Icon from "./Icon";

type Props<T extends string> = {
  label: string;
  options: Option<T>[];
  value: T | undefined;
  onChange: (v: T) => void;
  variant?: "list" | "cards";
};

export default function ChoiceList<T extends string>({ label, options, value, onChange, variant = "list" }: Props<T>) {
  const selected = options.findIndex((o) => o.value === value);
  const focusIndex = selected >= 0 ? selected : 0; // roving tabindex: one stop for the whole group

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.key === "ArrowDown" || e.key === "ArrowRight" ? 1 : e.key === "ArrowUp" || e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const buttons = e.currentTarget.querySelectorAll<HTMLButtonElement>("[role=radio]");
    const current = Array.from(buttons).indexOf(document.activeElement as HTMLButtonElement);
    const next = ((current >= 0 ? current : focusIndex) + step + options.length) % options.length;
    onChange(options[next].value);
    buttons[next]?.focus();
  };

  return (
    <div
      className={variant === "cards" ? "choice-cards" : "group choice-list"}
      role="radiogroup"
      aria-label={label}
      onKeyDown={onKeyDown}
    >
      {options.map((o, i) => {
        const checked = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={checked}
            tabIndex={i === focusIndex ? 0 : -1}
            className={variant === "cards" ? "choice-card" : "row choice-row"}
            onClick={() => onChange(o.value)}
          >
            <span className="choice__text">
              <span className="choice__label">{o.label}</span>
              {o.hint && <span className="choice__hint">{o.hint}</span>}
            </span>
            <span className="choice__check" aria-hidden="true">
              {checked && <Icon name="check" size={14} />}
            </span>
          </button>
        );
      })}
    </div>
  );
}
