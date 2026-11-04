// A small Apple-style alert for one genuinely irreversible action.
// Focus starts on the safe choice; Esc and the backdrop cancel; focus returns afterwards.
import { useEffect, useRef, type KeyboardEvent } from "react";

type Props = {
  open: boolean;
  title: string;
  message: string;
  cancelLabel: string;
  confirmLabel: string;
  onCancel: () => void;
  onConfirm: () => void;
};

export default function ConfirmDialog({ open, title, message, cancelLabel, confirmLabel, onCancel, onConfirm }: Props) {
  const cancel = useRef<HTMLButtonElement>(null);
  const confirm = useRef<HTMLButtonElement>(null);
  const returnTo = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (open) {
      returnTo.current = document.activeElement as HTMLElement | null;
      cancel.current?.focus();
    } else {
      returnTo.current?.focus?.();
    }
  }, [open]);

  if (!open) return null;

  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      onCancel();
    } else if (e.key === "Tab") {
      e.preventDefault(); // two buttons: Tab moves between them
      (document.activeElement === cancel.current ? confirm : cancel).current?.focus();
    }
  };

  return (
    <div className="alert-layer">
      <div className="alert-backdrop" onClick={onCancel} />
      <div className="alert" role="alertdialog" aria-modal="true" aria-labelledby="alert-title" aria-describedby="alert-text" onKeyDown={onKeyDown}>
        <h2 id="alert-title" className="alert__title">
          {title}
        </h2>
        <p id="alert-text" className="alert__text">
          {message}
        </p>
        <div className="alert__actions">
          <button ref={cancel} type="button" className="pill pill--quiet" onClick={onCancel}>
            {cancelLabel}
          </button>
          <button ref={confirm} type="button" className="pill pill--destructive" onClick={onConfirm}>
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
