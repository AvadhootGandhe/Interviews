// SearchField: a text field with a short suggestion list under it (WAI-ARIA combobox, list
// autocomplete). Nothing shows until the user types; arrows move, Enter picks, Esc closes.
import { useId, useMemo, useState, type KeyboardEvent, type ReactNode } from "react";
import { MAX_SUGGESTIONS, matchRange, suggest } from "../search/suggest";
import "../styles/search.css";

type Props = {
  id: string;
  value: string;
  onChange: (value: string) => void;
  options: readonly string[];
  placeholder?: string;
  disabled?: boolean;
  allowCustom?: boolean; // free text is fine: no "No matches" row
  ariaDescribedBy?: string;
  autoComplete?: string;
  maxLength?: number;
  inputClassName?: string;
};

function highlight(query: string, option: string): ReactNode {
  const range = matchRange(query, option);
  if (!range) return option;
  const [start, end] = range;
  return (
    <>
      {option.slice(0, start)}
      <strong>{option.slice(start, end)}</strong>
      {option.slice(end)}
    </>
  );
}

export default function SearchField({
  id, value, onChange, options, placeholder, disabled = false, allowCustom = false,
  ariaDescribedBy, autoComplete = "off", maxLength, inputClassName,
}: Props) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const listId = `${id}-listbox`;
  const optionId = `${id}-${useId().replace(/:/g, "")}-option`;

  const results = useMemo(() => suggest(value, options, MAX_SUGGESTIONS), [value, options]);
  const typed = value.trim() !== "";
  const empty = results.length === 0;
  const shown = open && !disabled && typed && !(empty && allowCustom);
  const activeIndex = shown && active < results.length ? active : -1;

  const close = () => {
    setOpen(false);
    setActive(-1);
  };
  const pick = (option: string) => {
    onChange(option);
    close();
  };

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.nativeEvent.isComposing) return; // the IME is still composing a character
    switch (e.key) {
      case "ArrowDown":
      case "ArrowUp": {
        if (!typed) return;
        e.preventDefault();
        if (!shown) {
          setOpen(true);
          setActive(empty ? -1 : e.key === "ArrowDown" ? 0 : results.length - 1);
          return;
        }
        if (empty) return;
        const n = results.length;
        if (e.key === "ArrowDown") setActive(activeIndex < 0 ? 0 : (activeIndex + 1) % n);
        else setActive(activeIndex < 0 ? n - 1 : (activeIndex - 1 + n) % n);
        return;
      }
      case "Enter":
        if (shown && activeIndex >= 0) {
          e.preventDefault(); // pick, don't submit the form
          pick(results[activeIndex]);
        }
        return;
      case "Escape":
        if (shown) {
          e.preventDefault();
          close();
        } else if (value) {
          e.preventDefault();
          onChange("");
        }
        return;
      case "Tab":
        close();
        return;
    }
  };

  return (
    <div className="search">
      <input
        id={id}
        type="text"
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={shown}
        aria-controls={listId}
        aria-activedescendant={activeIndex >= 0 ? `${optionId}-${activeIndex}` : undefined}
        aria-describedby={ariaDescribedBy}
        autoComplete={autoComplete}
        autoCorrect="off"
        spellCheck={false}
        placeholder={placeholder}
        disabled={disabled}
        maxLength={maxLength}
        className={inputClassName}
        value={value}
        onChange={(e) => {
          onChange(e.target.value);
          setOpen(true);
          setActive(-1);
        }}
        onFocus={() => {
          const typed = value.trim().toLowerCase();
          if (typed && !options.some((o) => o.toLowerCase() === typed)) setOpen(true);
        }}
        onBlur={close}
        onKeyDown={onKeyDown}
      />
      <ul id={listId} role="listbox" className="search__list" hidden={!shown}>
        {shown && empty && (
          <li className="search__option search__option--empty" role="option" aria-disabled="true" aria-selected="false">
            No matches
          </li>
        )}
        {shown &&
          results.map((option, i) => (
            <li
              key={option}
              id={`${optionId}-${i}`}
              role="option"
              aria-selected={i === activeIndex}
              className="search__option"
              onMouseDown={(e) => e.preventDefault()} // keep focus in the field so blur doesn't eat the click
              onMouseMove={() => i !== activeIndex && setActive(i)}
              onClick={() => pick(option)}
            >
              <span>{highlight(value, option)}</span>{/* one inline box: a flex row would drop the spaces */}
            </li>
          ))}
      </ul>
    </div>
  );
}
