import { forwardRef, useEffect, useImperativeHandle, useRef, type KeyboardEvent } from "react";
import Icon from "./Icon";

type Props = {
  value: string;
  onChange: (v: string) => void;
  onSend: () => void;
  disabled: boolean;
};

const MAX_CHARS = 4000;

// An iMessage-style pill field with a round send button.
const Composer = forwardRef<HTMLTextAreaElement | null, Props>(function Composer({ value, onChange, onSend, disabled }, ref) {
  const area = useRef<HTMLTextAreaElement>(null);
  useImperativeHandle(ref, () => area.current as HTMLTextAreaElement);

  useEffect(() => {
    const el = area.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 140)}px`;
  }, [value]);

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      onSend();
    }
  };

  return (
    <div className="composer">
      <label className="sr-only" htmlFor="answer">
        Your answer
      </label>
      <textarea
        id="answer"
        ref={area}
        className="composer__input"
        rows={1}
        maxLength={MAX_CHARS}
        placeholder="Type your answer"
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={onKeyDown}
      />
      <button type="button" className="composer__send" onClick={onSend} disabled={disabled || !value.trim()} aria-label="Send">
        <Icon name="arrowUp" size={18} />
      </button>
    </div>
  );
});

export default Composer;
