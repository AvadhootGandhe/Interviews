// Resume upload: drop a PDF or choose one. Reads it on the server and reports what was found.
import { useRef, useState, type DragEvent } from "react";
import { api, type ApiError, type ResumeUpload } from "../api";
import Icon from "./Icon";

const MAX_BYTES = 4 * 1024 * 1024; // the server limit (Vercel refuses bodies over 4.5 MB)

type State =
  | { kind: "idle" }
  | { kind: "reading"; name: string }
  | { kind: "done"; name: string; count: number }
  | { kind: "error"; message: string };

type Props = {
  onParsed: (upload: ResumeUpload, fileName: string) => void;
  onCleared: () => void;
  initialName?: string;
  initialCount?: number;
};

export default function UploadCard({ onParsed, onCleared, initialName, initialCount }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [state, setState] = useState<State>(
    initialName ? { kind: "done", name: initialName, count: initialCount ?? 0 } : { kind: "idle" },
  );
  const [over, setOver] = useState(false);

  const choose = () => input.current?.click();

  const read = async (file: File | undefined) => {
    if (!file) return;
    const isPdf = file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
    if (!isPdf) return setState({ kind: "error", message: "Please choose a PDF." });
    if (file.size > MAX_BYTES) return setState({ kind: "error", message: "This file is larger than 4 MB." });
    onCleared();
    setState({ kind: "reading", name: file.name });
    try {
      const upload = await api.uploadResume(file);
      setState({ kind: "done", name: file.name, count: upload.resume.items.length });
      onParsed(upload, file.name);
    } catch (e) {
      setState({ kind: "error", message: (e as ApiError).message });
    }
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    void read(e.dataTransfer.files?.[0]);
  };

  return (
    <div
      className={`upload upload--${state.kind}${over ? " is-over" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={onDrop}
    >
      <input
        ref={input}
        type="file"
        accept="application/pdf,.pdf"
        className="sr-only"
        tabIndex={-1}
        aria-hidden="true"
        onChange={(e) => {
          void read(e.target.files?.[0]);
          e.target.value = ""; // allow choosing the same file again
        }}
      />
      <span className={`upload__icon${state.kind === "done" ? " is-ok" : state.kind === "error" ? " is-error" : ""}`} aria-hidden="true">
        {state.kind === "reading" ? <span className="spinner" /> : <Icon name={state.kind === "done" ? "checkCircle" : state.kind === "error" ? "exclamationCircle" : "doc"} size={26} />}
      </span>
      <div className="upload__text" role="status" aria-live="polite">
        {state.kind === "idle" && (
          <>
            <p className="upload__title">Upload your resume</p>
            <p className="upload__sub">Drop a PDF here, up to 4 MB</p>
          </>
        )}
        {state.kind === "reading" && (
          <>
            <p className="upload__title">Reading your resume…</p>
            <p className="upload__sub">{state.name}</p>
          </>
        )}
        {state.kind === "done" && (
          <>
            <p className="upload__title">{state.name}</p>
            <p className="upload__sub">
              {state.count} {state.count === 1 ? "item" : "items"} found
            </p>
          </>
        )}
        {state.kind === "error" && (
          <>
            <p className="upload__title">That didn't work</p>
            <p className="upload__sub upload__sub--error">{state.message}</p>
          </>
        )}
      </div>
      {state.kind !== "reading" && (
        <button type="button" className="pill pill--quiet upload__action" onClick={choose}>
          {state.kind === "idle" ? "Choose file" : state.kind === "done" ? "Change" : "Choose another file"}
        </button>
      )}
    </div>
  );
}
