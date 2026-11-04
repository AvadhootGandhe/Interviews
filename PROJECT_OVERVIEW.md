# AI Interview: project overview

A 30-minute **mock interview for tech jobs**, by voice or by text. An AI interviewer called **Alex** asks the questions. A second AI quietly grades every answer, and at the end you get written feedback with no scores.

**Live:** https://ai-interview-sable-mu.vercel.app

This document explains the tech stack, how each part works, and the method behind the design. For the day-to-day commands see `CLAUDE.md`. For database setup see `steps_mongo.md`.

---

## 1. What the product does

| | Behavioral mode | Resume mode |
| --- | --- | --- |
| **You choose** | Company (or "General"), role, level | The same, plus a PDF resume |
| **Questions** | Behavioral only, never technical | Technical **and** behavioral, about your resume |
| **Order** | Competencies picked from real interview data | One main question per resume item, in resume order |

Every interview follows the same shape:

```
intro ("tell me about yourself")
  → main question → follow-ups → next main question → …
  → last question (final 8 minutes)
  → "Do you have any questions for me?"
  → Alex answers briefly and closes
  → feedback + "your interview path" map
```

---

## 2. Tech stack

### Frontend (`frontend/`)

| Tool | Version | Why |
| --- | --- | --- |
| React | 19.3 | UI, function components only |
| TypeScript | 7.0 | Types across the app and the API client |
| Vite | 8.3 | Dev server (proxies `/api`) and production build |
| Web Audio API | browser | Microphone level, voice line, audio playback |
| WebSocket | browser | Live speech-to-text stream to Deepgram |
| Canvas 2D | browser | The voice line and the star field, drawn every frame without React re-renders |
| `node --test` | Node 24 | Unit tests for every pure module |

There is no UI kit and no CSS framework. The design system is hand-built: tokens in `src/styles/tokens.css`, Apple-style controls built on native elements.

### Backend (`backend/`)

| Tool | Version | Why |
| --- | --- | --- |
| Python | 3.12 | |
| FastAPI | 0.162 | HTTP API |
| Pydantic / pydantic-settings | 2.14 / 2.16 | Request validation, model output validation, settings from env |
| LiteLLM | 1.106 | One interface to any model provider (Gemini, Claude, OpenAI, Ollama…) |
| pypdf | 6.21 | Reading uploaded resumes |
| pymongo (+ dnspython, certifi) | 4.19 | MongoDB Atlas |
| argon2-cffi | 25.1 | Password hashing |
| httpx | 0.28 | Deepgram calls |
| pytest + mongomock | 9.2 / 4.3 | Tests with no network and no database |

### Services

| Service | Used for |
| --- | --- |
| **Google Gemini** (`gemini-3.5-flash-lite`, via LiteLLM) | Interviewer, evaluator, reporter, resume parser, path-map labels. Swap models by changing env vars only. |
| **Deepgram** | Speech-to-text (`nova-3`, live over WebSocket) and Alex's voice (`aura-2-hera-en`, one constant voice) |
| **MongoDB Atlas** | Accounts, profiles, past interviews, **interviews in progress**, rate limits |
| **Vercel** | Hosting: one project, two services (Python API + static Vite site) |

---

## 3. Architecture

```mermaid
flowchart LR
  subgraph Browser
    UI[React app]
    MIC[Mic + Web Audio]
  end
  subgraph Vercel
    FE[Static Vite site]
    API[FastAPI: app.main]
  end
  UI -- "/api/*" --> API
  UI -- static files --> FE
  MIC -- "audio (WebSocket, short-lived token)" --> DGS[Deepgram STT]
  API -- "/voice/speak" --> DGT[Deepgram TTS]
  API -- LiteLLM --> LLM[Gemini]
  API -- pymongo --> DB[(MongoDB Atlas)]
```

### The one deep module

The API (`app/main.py`) talks to the interview through **one class**: `InterviewSession` (`app/interview/session.py`), which has four methods:

| Method | Does |
| --- | --- |
| `start()` | Alex greets and asks "tell me about yourself" |
| `answer(text)` | Grades the answer, decides the next move, has Alex phrase it. **Atomic**: if any model call fails, nothing changes and the answer can be sent again. |
| `end()` | Ends early (no model call, safe to repeat) |
| `report()` / `journey()` | Feedback and the path map, built once and cached |

Everything else is hidden inside: the timer, follow-up counting, topic picking, grading and phrasing.

### Seams (swap points)

Every outside dependency enters through a small interface with a real version and a fake version:

| Seam | Real | Fake (tests) |
| --- | --- | --- |
| `LLM` (`app/llm.py`) | `LiteLLMAdapter` | `FakeLLM` (scripted replies) |
| `VoiceProvider` (`app/voice.py`) | `DeepgramVoice` | `FakeVoice` |
| Storage (`app/db.py`) | `Mongo*Repo` | `Memory*Repo` |
| Clock | `time.time` | `FakeClock` (move time without sleeping) |

`create_app(...)` takes every dependency as a parameter, so tests build the whole app with fakes.

---

## 4. How an interview turn works

### The three AI roles

| Role | File | Job |
| --- | --- | --- |
| **Interviewer "Alex"** | `interviewer.py` | Phrases every turn: exactly one question, warm, senior, never claims inside facts about the company |
| **Evaluator** | `evaluator.py` | Silently grades each answer as JSON |
| **Reporter** | `report.py` | Writes the final feedback |
| (Path-map labeller) | `journey.py` | Names each node of the path map in 2–4 words |

### The evaluator: four pillars

Every answer is graded 1–5 on **trustworthiness, clarity, correctness, depth**. The evaluator also returns gaps, the weakest pillar, a follow-up angle, an optional "derived question", the topic, and whether the answer was off-topic. The output is validated with Pydantic. If the model returns bad JSON, a safe fallback grade keeps the interview going.

### The decision: `policy.py::next_step()`

A **pure function** (no I/O) decides the next move. It checks these rules in order:

1. **Close** if time is up or "any questions?" was already asked.
2. Ask **"Do you have any questions for me?"** after the last question.
3. Ask the **last question** once inside the final 8-minute window.
4. Every main question gets **at least one follow-up**.
5. A **weak answer** (pillar average < 3.5, or off-topic) gets a follow-up, up to 2 per question.
6. A **derived question** when the answer opens a natural new thread (at most 2 in a row).
7. Otherwise the **next main question**.

### One `answer()` call

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as FastAPI
  participant S as InterviewSession
  participant E as Evaluator (LLM)
  participant P as policy.next_step
  participant I as Interviewer (LLM)
  participant D as MongoDB
  B->>A: POST /api/sessions/{id}/answer
  A->>D: load live interview (+ version)
  A->>S: rebuild from snapshot
  S->>E: grade answer (4 pillars, JSON)
  S->>P: state + grade → next action
  S->>I: phrase the next turn
  S-->>A: reply (commit only if all calls succeeded)
  A->>D: save snapshot if version unchanged
  A-->>B: Alex's next line
```

### Reference questions

- The user's 958 MB file of real interview questions (`by_company_profile_level_topic.json`) is **never loaded at runtime**. `scripts/build_reference.py` filters it once into `data/reference.json` (about 1 MB, 1,440 companies). The filter keeps behavioral questions only and tags each one with a competency.
- `data/behavioral_bank.json` fills thin spots, for example every "Fresher" block.
- At start, the exact company + role + level block goes into **both** Alex's and the evaluator's prompts as context. Alex rephrases the questions and never reads them out word for word.
- **Role titles are real.** The data groups roles under 8 internal keys (Backend, ML Engineer, …), but every screen and prompt shows the company's real title, for example "Software Development Engineer" at Amazon (`role_titles.py`).

### Feedback

- **No numbers.** For each pillar the feedback says whether it was lacking, with a reason pointing to a specific answer, then lists "Skills to improve". If the model writes a digit, the feedback is regenerated once, then the digits are stripped.
- **Your interview path:** You → About you → each thread, with derived threads indented under the thread they came from. The shape comes from the session data. A model only names the nodes, and if that call fails the nodes fall back to topic names.

---

## 5. Resume mode

```
PDF upload
  → checks: ≤ 4 MB, ≤ 10 pages, has text            (resume/extract.py)
  → redact email, phone, links                         (before any model sees it)
  → split into sections / entries / skills in Python   (resume/sections.py)
  → one model call fills a strict Pydantic schema      (resume/parse.py)
  → review screen: untick items, pick the mix
      (More technical / Balanced / More behavioral)
  → build_resume_block: one topic per item, in order   (resume/plan.py)
```

- Leadership items always open behaviorally. In "Balanced" mode, technical and behavioral openings alternate item by item.
- Technical reference questions come from `data/technical_reference.json`; Behavioral mode never uses this file.
- **Privacy:** the PDF and its raw text are never stored. The upload returns the parsed resume, and the browser sends it back with Start, where it is checked and redacted again. The live interview, including the questions drawn from the resume, sits in MongoDB and is deleted 2 hours after the last answer.

---

## 6. Voice

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API
  participant DG as Deepgram
  A-->>B: Alex's line (text)
  B->>A: POST /voice/speak (only text Alex really said)
  A->>DG: TTS (aura-2-hera-en)
  DG-->>B: audio → plays; captions follow playback
  Note over B: mic opens only after Alex's audio ends
  B->>A: POST /voice/token
  A->>DG: grant (60 s token)
  B->>DG: WebSocket: live audio → live words
  Note over B: 2.5 s of silence → answer is sent
```

- **Turn-taking** (`useVoiceTurns.ts`) cycles through *speaking → listening → thinking*. The mic never listens while Alex talks.
- **One voice, always.** There is no browser-voice fallback, because a fallback once made the voice change mid-interview. A failed line is retried once, then shown as a caption only.
- **Captions** follow the audio word by word (`reveal.ts`), timed to what the ear actually hears (output latency is subtracted, plus a 300 ms delay). They show at most 3 lines and turn pages like subtitles (`pages.ts`).
- **The voice line** is three Siri-style curves drawn on a canvas, in a calm sky blue while Alex speaks. While you speak, it shows your loudness zone (quiet / good / loud), based on standard call levels.
- `/voice/speak` only speaks text Alex actually said in this interview, so it can't be used as a free text-to-speech service.

---

## 7. Storage

### Without a database (local dev)

There are no accounts. Live interviews stay in memory, and finished ones are written as JSON files to `backend/sessions/`.

### With MongoDB Atlas (production)

| Collection | Holds | Kept |
| --- | --- | --- |
| `users` | email + Argon2 hash | until deleted |
| `auth_sessions` | SHA-256 of sign-in tokens | 7 days (TTL index) |
| `profiles` | "About you" profile (CGPA stored, never sent to a model) | until deleted |
| `interviews` | finished interviews: transcript, feedback, path map | until deleted |
| `live_interviews` | interviews in progress | 2 h after the last change (TTL index) |
| `rate_limits` | request counts per IP / email (hashed) | minutes to 1 h (TTL index) |

**Why live interviews are in the database:** on Vercel, every request can reach a different server instance. Each turn therefore:

1. loads the interview's snapshot;
2. rebuilds `InterviewSession` with fresh model clients (`snapshot()` / `restore()`);
3. runs the turn;
4. saves it back **only if the version number hasn't changed**.

If two requests race (for example a double-sent answer), the second save is refused and the user is asked to try again, so the interview is never corrupted. The feedback and the path map are saved as separate fields, because they are built side by side, possibly on different instances.

---

## 8. Accounts and security

| Area | How |
| --- | --- |
| Passwords | Argon2, at least 8 characters. A login with an unknown email takes as long as a wrong password. |
| Sign-in cookie | Random token in an `httpOnly`, `SameSite=Lax` cookie, `Secure` everywhere except localhost. Only its SHA-256 is stored. Lasts 7 days; "Sign out on all devices" ends every sign-in. |
| Login errors | Always "Email or password is wrong" |
| Login limits | 5 failures per email and 20 per IP per 15 minutes, shared across instances through Mongo |
| Rate limits | Per IP on every costly route: sign-up, login, start, answer, resume, voice, feedback |
| Cross-site requests | POST/PUT from another site get 403 (Origin + `Sec-Fetch-Site` check) |
| Headers | CSP, HSTS, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy` (mic on this site only); API responses use `Cache-Control: no-store` |
| Ownership | Past interviews, and live interviews started while signed in, open only for their owner |
| Audit log | Sign-ups, logins, failed logins, sign-outs, blocked and rate-limited requests go to the Vercel logs, with emails hashed |
| Secrets | Only in `backend/.env` (never uploaded; see `.vercelignore`) and Vercel's encrypted environment variables. No key ever reaches the browser. |
| Dependencies | Backend packages pinned to exact versions; the frontend uses `package-lock.json` |
| Privacy | Contact details are redacted before any model call; CGPA is never sent to a model; resume uploads are never stored |

---

## 9. Frontend structure

```
App.tsx  (Account) → (Profile) → Start → (Resume review) → Interview → Feedback
                                   └─ circle top-right → Me → Past interviews → saved Feedback
```

- **Pure logic in its own modules**, each with a test file next to it: turn-taking states, loudness zones, wave maths, springs, caption timing and paging, path-map layout, profile rules and the API client.
- **Visual language:**
  - *Daylight* before the interview: sky wash, frosted cards, a pastel ribbon.
  - *Night* during the interview: a dark starry stage, with a 900 ms dusk fade into it.
  - Feedback: a plain light page.
- **Comfort and accessibility:**
  - No pure-white page backgrounds, nothing that flashes, slow motion only.
  - Follows the device's dark mode.
  - Respects reduced motion, reduced transparency and higher contrast.
  - Controls are native underneath: a real checkbox, a radio group, `<select>`, dialogs that trap focus.
  - Every colour, radius and easing comes from `tokens.css`.

---

## 10. Methodology

1. **Deep modules, narrow interfaces.** The whole interview hides behind four methods, so the API and the UI never know how a turn is decided.
2. **Pure core, thin shell.** Decisions (`policy.next_step`), maths (`wave.ts`, `level.ts`, `reveal.ts`) and layout (`journey/layout.ts`) are pure functions. I/O lives at the edges.
3. **Seams for everything external.** Models, voice, storage and time each go through one interface, so the app can run fully offline and tests never need keys, a network or a database.
4. **Atomic turns.** State only changes after every model call succeeds; failures leave the interview exactly where it was.
5. **Validate model output, never trust it.** Strict Pydantic schemas, one retry, safe fallbacks, and facts from the session override model text in the report.
6. **Product rules are written down and guarded.** The two modes, the 4-pillar evaluator, the follow-up order, the privacy rules and the auth rules are fixed. Changing them needs explicit approval (`CLAUDE.md`, the project skill).
7. **Lessons become rules.** Each past bug, such as the voice switching mid-interview or captions running ahead of the audio, is recorded in the project skill with its fix, so it isn't repeated.

### Testing

| Check | Command | Covers |
| --- | --- | --- |
| Backend | `cd backend && .venv/bin/python -m pytest` | About 1,000 tests: policy, session, prompts, report, resume, API, auth, security, live interviews across two app instances |
| Frontend | `cd frontend && npm test` | Pure modules (`node --test`) |
| Types | `npx tsc --noEmit` | |
| Build | `npm run build` | |
| Real-app check, no keys | stand-in stack in `.agents/skills/ai-interview-project/scripts/` | Scripted models, fake Deepgram, browser smoke test with a simulated microphone (never the real one) |

All four checks must pass before any change is finished. UI changes are also checked in screenshots at desktop, tablet and phone sizes.

---

## 11. Deployment

- **Vercel, one project, two services** (root `vercel.json`): `backend/` (FastAPI, `app.main:app`) serves `/api/*`, and `frontend/` (Vite build) serves everything else. Both ship together in every deployment, so the frontend and API never get out of step.
- **Environment variables** in Vercel:
  - `INTERVIEWER_MODEL`, `EVALUATOR_MODEL` and their API keys;
  - `DEEPGRAM_API_KEY`;
  - `MONGODB_URI`, `MONGODB_DB`.
  - The keys and the database link are stored as sensitive.
- **Deploy:** `npx vercel deploy --prod` from the repo root.
- **Limits that shaped the code:** Vercel caps request bodies at 4.5 MB, so resumes are capped at 4 MB. Server instances share nothing, so live interviews and rate limits live in MongoDB.
