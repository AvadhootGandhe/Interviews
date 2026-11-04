// One short-lived Deepgram connection per turn: microphone -> MediaRecorder -> WebSocket.

export type ListenerEvents = {
  onResult: (text: string, isFinal: boolean) => void;
  onError: (reason: "unavailable" | "dropped") => void;
};

export type Listener = {
  /** Stop recording. With flush, wait briefly for Deepgram's last words, then close. */
  stop: (opts?: { flush?: boolean }) => Promise<void>;
};

const FLUSH_TIMEOUT_MS = 1200;

export function pickMimeType(): string | undefined {
  const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
  return candidates.find((t) => MediaRecorder.isTypeSupported(t));
}

type DeepgramMessage = {
  type?: string;
  is_final?: boolean;
  from_finalize?: boolean;
  channel?: { alternatives?: { transcript?: string }[] };
};

export function startListening(stream: MediaStream, url: string, token: string, events: ListenerEvents): Listener {
  // The temporary token is sent as a WebSocket subprotocol: browsers cannot set headers.
  const ws = new WebSocket(url, ["bearer", token]);
  const queue: Blob[] = []; // audio recorded before the socket is open, so first words are not lost
  let opened = false;
  let stopping = false;
  let finished = false;
  let flushed: (() => void) | null = null;

  const mime = pickMimeType();
  const recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);

  recorder.ondataavailable = (e) => {
    if (!e.data.size) return;
    if (opened && ws.readyState === WebSocket.OPEN) ws.send(e.data);
    else queue.push(e.data);
  };

  ws.onopen = () => {
    opened = true;
    for (const chunk of queue.splice(0)) ws.send(chunk);
  };
  ws.onmessage = (m) => {
    let msg: DeepgramMessage;
    try {
      msg = JSON.parse(String(m.data)) as DeepgramMessage;
    } catch {
      return;
    }
    if (msg.type !== "Results") return;
    events.onResult(msg.channel?.alternatives?.[0]?.transcript ?? "", !!msg.is_final);
    if (msg.from_finalize) flushed?.();
  };
  const fail = () => {
    if (!stopping && !finished) {
      finished = true;
      events.onError(opened ? "dropped" : "unavailable");
    }
    flushed?.();
  };
  ws.onerror = fail;
  ws.onclose = fail;

  recorder.start(250);

  return {
    async stop({ flush = true } = {}) {
      if (stopping) return;
      stopping = true;
      if (recorder.state !== "inactive") {
        const stopped = new Promise<void>((resolve) => recorder.addEventListener("stop", () => resolve(), { once: true }));
        recorder.stop(); // emits the last audio chunk first
        await stopped;
      }
      if (flush && ws.readyState === WebSocket.OPEN) {
        await new Promise<void>((resolve) => {
          flushed = resolve;
          window.setTimeout(resolve, FLUSH_TIMEOUT_MS);
          ws.send(JSON.stringify({ type: "Finalize" }));
        });
      }
      if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "CloseStream" }));
      ws.close();
      finished = true;
    },
  };
}
