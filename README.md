<p align="center"><img src="docs/banner.svg" alt="AI Interview" width="100%"></p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat&logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/FastAPI-backend-009688?style=flat&logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/React-19-149ECA?style=flat&logo=react&logoColor=white" alt="React 19">
  <img src="https://img.shields.io/badge/TypeScript-strict-3178C6?style=flat&logo=typescript&logoColor=white" alt="TypeScript">
  <img src="https://img.shields.io/badge/Vite-dev%20server-646CFF?style=flat&logo=vite&logoColor=white" alt="Vite">
  <img src="https://img.shields.io/badge/MongoDB-optional-47A248?style=flat&logo=mongodb&logoColor=white" alt="MongoDB">
  <img src="https://img.shields.io/badge/Deepgram-voice-13EF93?style=flat" alt="Deepgram voice">
  <img src="https://img.shields.io/badge/LiteLLM-any%20model-6E56CF?style=flat" alt="LiteLLM, any model">
  <img src="https://img.shields.io/badge/LangChain-runnables-1C3C3C?style=flat" alt="LangChain runnables">
</p>

**AI Interview** is a 30-minute mock interview for tech jobs that you do out loud. Pick a company, role and level, or upload your resume, and Alex, a senior interviewer for that exact job title, talks you through a real interview: an intro, main questions, follow-ups that dig into what you actually said, a final question and your chance to ask her something. A second agent quietly grades every answer, and at the end you get plain-English feedback on where you fell short and what to practise next. No scores, no numbers.

**Private by design.** Resumes stay in memory for 2 hours and are never written to disk, and your email, phone and links are removed before any model sees them. The Deepgram key never reaches the browser; it only gets a short-lived token. If you create an account, your CGPA is saved to your profile but never sent to a model. Passwords are hashed with Argon2.

<p align="center">
  <a href="#highlights">Highlights</a> ·
  <a href="#two-modes">Modes</a> ·
  <a href="#how-an-interview-flows">Flow</a> ·
  <a href="#tech-stack">Tech stack</a> ·
  <a href="#getting-started">Getting started</a> ·
  <a href="#accounts--database">Accounts</a> ·
  <a href="#voice-deepgram">Voice</a> ·
  <a href="#models">Models</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#troubleshooting">Troubleshooting</a>
</p>

## Highlights

- **A real conversation.** Alex speaks with one natural voice, the mic opens only when she's done, and your words appear live as you talk.
- **Follow-ups that listen.** Every main question gets at least one probe; a weak or off-topic answer gets another; an answer that opens a thread gets a natural derived question.
- **Real job titles.** "Software Development Engineer at Amazon", not "Backend". Over 1,400 companies, eight role families, four levels (Fresher, SDE-1, SDE-2, Senior).
- **Feedback without numbers.** For each of four pillars, whether you lacked it and why, pointing at a specific answer, plus skills to improve and a map of the path the interview took.
- **Optional accounts.** Sign in to keep your profile and reopen past interviews, or continue as a guest.
- **Any model.** Run Alex and the evaluator on any provider, through LangChain and LiteLLM, each with its own key if you like.
- **Apple-like UI.** Light setup pages, a dark starry interview stage, and a voice line of three Siri-style curves.

## Two modes

| | Behavioral | Resume |
|---|---|---|
| **Scope** | Behavioral only, never technical. No coding, DSA, system design or trivia. | Technical and behavioral, anchored in your resume. |
| **You choose** | Company (or "General"), role and level. | The same, plus a PDF resume (4 MB, 10 pages max). |
| **Questions** | Real situations from your experience: ownership, conflict, failure, ambiguity, leadership. | One main question per resume item you keep on the review screen, in resume order. |
| **Mix** | n/a | **More technical**, **Balanced** (alternates item by item) or **More behavioral**. Leadership items always open behaviorally. |

If you go deep into technical detail in Behavioral mode, Alex steers you back to your role, your decisions, the people involved and the outcome.

## How an interview flows

```
intro ("tell me about yourself")
  → main question → follow-ups → next main question → …
  → last question (in the final window)
  → "Do you have any questions for me?"
  → feedback
```

- **Alex** phrases every turn: one question at a time, warm and senior, never claiming inside knowledge of the company.
- **The evaluator** silently grades each answer on four pillars: **trustworthiness, clarity, correctness and depth**. Those grades decide whether Alex follows up or moves on.
- **The report** says, for each pillar, whether you lacked it, with a reason tied to a specific answer, then lists skills to improve. It contains no numbers.
- **"Your interview path"** shows the route the conversation took: you → about you → each thread, with derived threads indented under the one they came from. Names only, no judgement.
- **End early** with the "End" chip; you still get feedback on the answers so far.

## Tech stack

| Layer | What it uses | What it does here |
|---|---|---|
| **Backend** | Python 3.12, FastAPI, Uvicorn, Pydantic + pydantic-settings | The API, request validation and settings from env. `create_app(...)` takes every dependency, so each one can be swapped. |
| **AI models** | LangChain (`langchain-core`, `langchain-litellm`) over LiteLLM | Three model roles (interviewer, evaluator, reporter) plus the path-map labeller, each on any provider by model string. Retries, JSON repair and the report's rewrite are LangChain runnables. |
| **Interview logic** | Plain Python: a pure policy function | Decides every turn (follow-up, derived question, next question, warnings, close), so the structure never depends on the model. |
| **Voice** | Deepgram Nova-3 (live speech-to-text) and Aura-2 (text-to-speech), Web Audio API | The browser streams the mic to Deepgram with a short-lived token; Alex's lines are spoken with one constant voice and captions follow the audio. |
| **Resumes** | pypdf, regex redaction, LangChain-parsed structure | Reads the PDF, removes contact details, sections the text, then the model fills a validated resume shape. |
| **Storage (optional)** | MongoDB (pymongo; Atlas or Docker) | Accounts, profiles, past interviews, live interviews (auto-deleted 2 h after the last turn) and shared rate limits. Without it: in memory and JSON files. |
| **Auth & safety** | Argon2 (argon2-cffi), httpOnly cookie sessions, per-IP rate limits, Origin check, CSP | Passwords hashed, only token hashes stored, costly routes rate-limited, security headers on every response. |
| **Frontend** | React 19, TypeScript, Vite | All screens, no UI kit; design tokens in CSS custom properties; voice turn-taking in one hook. |
| **Deployment** | Vercel (two services from the root `vercel.json`) | Backend on `/api`, frontend for the rest; any instance can serve any turn. |

## Getting started

You need Python 3.12 and Node 20+. The backend and frontend run as two servers.

**1. Backend** (port 8001)

```sh
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # add a model key, and a Deepgram key for voice
.venv/bin/uvicorn app.main:app --port 8001
```

**2. Frontend**, in a second terminal

```sh
cd frontend
npm install
API_PROXY=http://127.0.0.1:8001 npm run dev
```

**3. Open** http://localhost:5173 in Chrome and allow the microphone when asked.

Check the backend is up with `curl http://127.0.0.1:8001/api/companies`. The reply includes `"voice": true` when the Deepgram key was loaded.

## Accounts & database

Accounts are optional. With MongoDB configured you can sign up with an email and password; your profile and every finished interview are saved, and **Past interviews** reopens any saved feedback and path map, even after a server restart. Guests can always choose **Continue as guest**.

Start MongoDB locally with Docker, or use a [MongoDB Atlas](https://www.mongodb.com/atlas) connection string:

```sh
docker run -d --name ai-interview-mongo -p 27017:27017 mongo:8
```

Then add to `backend/.env` and restart the backend:

| Variable | Example / default | What it does |
|---|---|---|
| `MONGODB_URI` | `mongodb://localhost:27017` | Turns on accounts and database storage. |
| `MONGODB_DB` | `ai_interview` (default) | Database name. |
| `COOKIE_SECURE` | unset (default) | Unset: the sign-in cookie is `Secure` everywhere except `http://localhost`. Set `true`/`false` to force it. |

**Without `MONGODB_URI`** the app runs as before: finished interviews are saved as JSON files in `backend/sessions/`, there is no sign-in, and your profile lives only in the browser tab.

Password reset is not available yet.

## Voice (Deepgram)

Add `DEEPGRAM_API_KEY` to `backend/.env`. Without it the app is a text chat.

1. Alex speaks. Your mic is closed.
2. When her audio ends, the mic opens and your words appear live.
3. About 2.5 seconds after you stop, a short countdown sends your answer. Speaking again cancels it; **Done** sends right away.
4. The voice line shows your level: yellow if too quiet, green when good, red if too loud.
5. **Type instead** switches a turn to the text box.

Alex always speaks with **one voice, `aura-2-hera-en`**. There is no fallback voice, so it never changes mid-interview: if a line fails, it is retried once and then shown as a caption only.

Settings (defaults): `STT_MODEL=nova-3`, `STT_LANGUAGE=en` (try `en-IN`), `TTS_MODEL=aura-2-hera-en`, `VOICE_SILENCE_MS=2500`.

## Models

Any [LiteLLM model string](https://docs.litellm.ai/docs/providers) works, and each agent can use a different one:

```sh
INTERVIEWER_MODEL=gemini/gemini-flash-lite-latest
EVALUATOR_MODEL=gemini/gemini-flash-latest   # defaults to INTERVIEWER_MODEL
REPORT_MODEL=                                # defaults to EVALUATOR_MODEL
RESUME_MODEL=                                # parses resumes; defaults to EVALUATOR_MODEL

# Either one key per agent (the report and resume parser use the evaluator's)...
INTERVIEWER_API_KEY=...
EVALUATOR_API_KEY=...
# ...or one provider key
GEMINI_API_KEY=...          # or ANTHROPIC_API_KEY, OPENAI_API_KEY, ...
```

| Knob | Default | Meaning |
|---|---|---|
| `INTERVIEW_MINUTES` | `30` | Length of the interview |
| `FINAL_WINDOW_MINUTES` | `8` | When Alex moves to the last question |
| `PASS_THRESHOLD` | `3.5` | Pillar average below this gets a follow-up |
| `MIN_FOLLOW_UPS` | `1` | Probes every main question gets |
| `MAX_FOLLOW_UPS` | `2` | Most follow-ups per main question |
| `MAX_DERIVED_CHAIN` | `2` | Most derived questions in a row |

To try the timing quickly: `INTERVIEW_MINUTES=6 FINAL_WINDOW_MINUTES=2`.

## Architecture

```mermaid
flowchart LR
  B["Browser<br/>React 19 + Vite"] <-->|"/api (same origin)"| F["FastAPI<br/>InterviewSession"]
  F --> A["Alex<br/>interviewer"]
  F --> E["Evaluator<br/>4 pillars"]
  F --> R["Reporter<br/>feedback + path map"]
  A & E & R -.->|LangChain + LiteLLM| M[("Any LLM")]
  F <-->|"speech + short-lived token"| D["Deepgram"]
  B <-->|"live transcripts"| D
  F <-->|"optional"| G[("MongoDB")]
```

Key backend modules (`backend/app/`):

| Module | Job |
|---|---|
| `interview/session.py` | `InterviewSession`: start, answer, report, end. The one module the API talks to. |
| `interview/policy.py` | `next_step()`: a pure function that picks follow-up, derived question, last question or close. |
| `llm.py` | Model seam: LangChain `ChatLiteLLM`, any provider through LiteLLM. |
| `chains.py` | LangChain helpers for the retry and repair loops. |
| `voice.py` | Voice seam: Deepgram speech and live transcripts. |
| `db.py` | Storage seam: MongoDB repositories; off without `MONGODB_URI`. |
| `auth.py` | Argon2 password hashing, the session cookie, and a login limiter. |
| `question_bank.py` | Looks up reference questions for a company, role and level. |
| `role_titles.py` | Real job titles per company ("Software Development Engineer" at Amazon). |
| `resume/` | PDF checks, contact redaction, sectioning, parsing and the resume question plan. |

The frontend (`frontend/src/`) is React with no UI kit. Turn-taking lives in `voice/useVoiceTurns.ts`; design tokens live only in `styles/tokens.css`.

## Question data

Reference questions come from a large source file (`by_company_profile_level_topic.json`, about 958 MB), which is **never loaded at runtime**. One-time scripts boil it down:

```sh
cd backend
.venv/bin/python scripts/build_reference.py            # → data/reference.json (behavioral, about 1 MB)
.venv/bin/python scripts/build_technical_reference.py  # → data/technical_reference.json (Resume mode)
```

`data/behavioral_bank.json` is a built-in behavioral bank that fills gaps (every Fresher interview, for example). Alex uses the questions as context and rephrases them; she never reads them out word for word.

## Troubleshooting

| Problem | Fix |
|---|---|
| "address already in use" | Use another port, e.g. `--port 8002`, and the same port in `API_PROXY`. |
| Resume upload or grading fails with a JSON error | The model may spend its reply limit on thinking. Raise `max_tokens` in `backend/app/llm.py`. |
| No voice, text chat only | Check `DEEPGRAM_API_KEY` in `backend/.env`, then restart the backend. |
| Changed `.env` but nothing changed | Restart the backend; it reads `.env` only at startup. |
| Can't sign in, or no sign-in option | `MONGODB_URI` is not set, or MongoDB isn't running. Start it (see [Accounts & database](#accounts--database)) and restart the backend. |
| Backend won't start: "Could not reach MongoDB" | `MONGODB_URI` is set but MongoDB isn't running. Start it, or remove `MONGODB_URI` from `backend/.env` to run without accounts. |
