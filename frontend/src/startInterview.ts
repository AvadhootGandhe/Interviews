// Starting an interview from any screen: unlock audio, ask for the mic once, create the
// session, and build what the app keeps in sessionStorage. Call it straight from a click.
import { api, type StartParams } from "./api";
import { newId, type SavedSession } from "./session";
import { acquireMic, releaseMic, unlockAudio } from "./voice/mic";

const MIC_BLOCKED =
  "Microphone access was blocked, so this interview is text only. Allow the microphone in your browser, then turn voice on.";

export async function startInterview(params: StartParams, wantsVoice: boolean): Promise<SavedSession> {
  if (wantsVoice) unlockAudio(); // must run inside the click
  const micAllowed = wantsVoice ? acquireMic().then(() => true, () => false) : Promise.resolve(false);
  try {
    const r = await api.start(params);
    const micOk = await micAllowed;
    return {
      sessionId: r.session_id,
      name: params.name,
      company: params.company,
      role: params.role,
      roleTitle: r.role_title,
      level: params.level,
      mode: params.mode ?? "behavioral",
      voice: r.voice,
      voiceOn: wantsVoice && r.voice && micOk,
      voiceNote: wantsVoice && !micOk ? MIC_BLOCKED : undefined,
      endsAt: r.ends_at,
      done: r.done,
      finalSeen: false,
      view: "interview",
      messages: [{ id: newId(), role: "interviewer", text: r.message }],
    };
  } catch (err) {
    if (wantsVoice) releaseMic();
    throw err;
  }
}
