import { INTERVIEWER } from "../labels";
import type { Message } from "../session";

// Messages-style bubble: the interviewer in gray on the left, you in blue on the right.
export default function ChatBubble({ message }: { message: Message }) {
  const mine = message.role === "candidate";
  return (
    <div className={`bubble-row ${mine ? "bubble-row--me" : "bubble-row--them"}`}>
      {message.final && <span className="bubble-row__tag">Last question</span>}
      <p className="bubble">
        <span className="sr-only">{mine ? "You said: " : `${INTERVIEWER} said: `}</span>
        {message.text}
      </p>
    </div>
  );
}
