# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

**Load the `ai-interview-project` skill before changing, running or testing anything.** It is the full project guide (product rules, architecture map, design system, lessons learned). This file is the short version. Where `README.md` disagrees with the skill, trust the skill.

Skills live in `.agents/skills/` (symlinked into `.claude/skills/`): `ai-interview-project` (this project), `ui-taste` and `ios-design` (any UI work), `codebase-design` (module and seam design). The user's standing request: split any task with more than one part across parallel subagents with disjoint files (the skill's "How to work here" has the brief format). Git: `main` is the app without the landing page, `landing-page` adds it.

## What this is

A 30-minute mock interview for tech jobs, by voice or text. FastAPI backend (`backend/`, Python 3.12, venv at `backend/.venv`) and React 19 + Vite + TS frontend (`frontend/`, no UI kit). Two modes:
- **Behavioral:** behavioral questions only, never technical.
- **Resume:** technical and behavioral questions about an uploaded PDF resume.

## Commands

```sh
# Backend (port 8000 is taken by VS Code on this machine; use 8001)
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
cp .env.example .env   # INTERVIEWER_MODEL / EVALUATOR_MODEL are LiteLLM strings (user runs Gemini); no DEEPGRAM_API_KEY = text chat only
.venv/bin/uvicorn app.main:app --port 8001

# Optional: accounts + saved interviews (set MONGODB_URI=mongodb://localhost:27017 in backend/.env)
docker run -d --name ai-interview-mongo -p 27017:27017 mongo:8

# Frontend
cd frontend && npm install && API_PROXY=http://127.0.0.1:8001 npm run dev   # http://localhost:5173

# Tests (no keys, no network, no database: FakeLLM, FakeVoice, fake clock, in-memory repos)
cd backend && .venv/bin/python -m pytest
cd backend && .venv/bin/python -m pytest tests/test_policy.py -q          # one file
cd backend && .venv/bin/python -m pytest tests/test_policy.py::<name> -q  # one test
cd frontend && npm test                          # node --test on pure modules
cd frontend && node --test src/journey/layout.test.ts   # one file
cd frontend && npx tsc --noEmit                  # type-check only
cd frontend && npm run build                     # runs tsc --noEmit, then vite build

# Rebuild question data (only after source or filter changes)
cd backend && .venv/bin/python scripts/build_reference.py            # behavioral
cd backend && .venv/bin/python scripts/build_technical_reference.py  # resume mode
```

`npm test` lists its test folders by hand in `frontend/package.json`. A `*.test.ts` file in a new folder won't run until you add that folder there. Edge-case tests sit beside the main ones (`tests/test_edge_*.py`, `*.edge.test.ts`).

Before finishing, run all four checks: pytest, `npm test`, `tsc` and `build`. To run the real app without API keys (fake Deepgram, scripted models, browser smoke test), use the stand-ins in `.agents/skills/ai-interview-project/scripts/`. The skill has the commands. Never test against the user's own 5173/8001 servers (if 5173 is busy, Vite moves the stand-in to 5174; check its log), and never use the real microphone. For UI changes, screenshot at 1440×900, 1024×768 and 390×844 and save a receipt in `frontend/visual-evidence/`, checked with `.agents/skills/ui-taste/scripts/verify-visual-evidence.mjs`.

## Architecture in brief

- **One deep module:** the API (`app/main.py`) talks only to `InterviewSession` (`app/interview/session.py`: `start` / `answer` / `report` / `end`). `create_app(...)` takes every dependency, so tests can swap in fakes.
- **Three model roles**, all through the `LLM` seam (`app/llm.py`, LiteLLM or FakeLLM):
  - interviewer "Alex" (`interviewer.py`) phrases each turn;
  - evaluator (`evaluator.py`) grades each answer on 4 pillars (trustworthiness, clarity, correctness, depth);
  - reporter (`report.py`) writes the feedback, which contains no numbers.
  - `journey.py` makes one more call that names the nodes of the interview path map.
- **Turn decisions** come from `policy.py::next_step()`, a pure function. Its order is: close → candidate asks to end → conduct (warning, or terminate on the 3rd offence) → "any questions?" → final question → can't answer (one easier version, then move on) → minimum follow-up → follow-up on a weak answer → derived question → next main question. Extend it; don't replace it. Its limits (`MIN_FOLLOW_UPS`, `MAX_FOLLOW_UPS`, `MAX_DERIVED_CHAIN`) come from env via `config.py`, plus `MAX_CONDUCT_STRIKES`. The evaluator's `conduct` flag (`ok` / `off_topic` / `disrespectful`) is moderation only, never a pillar.
- **Reference data:** `question_bank.py` resolves company + role key + level from `data/reference.json` (built from the user's 958 MB `by_company_profile_level_topic.json`, which must never be loaded at runtime), with gaps filled from `data/behavioral_bank.json`.
  - Role keys are internal only. Every prompt and screen shows the real title from `role_titles.py::job_title` (`block.role_title`).
  - Resume mode (`app/resume/`): extract + redact contact details → section the text → parse with the model → `build_resume_block` puts one topic per selected item, in order. Uploads and raw resume text are never stored: the browser sends the parsed resume back with Start.
- **Voice:** goes through the `VoiceProvider` seam (`app/voice.py`, Deepgram or FakeVoice). There is one Deepgram voice and no fallback voice. In the frontend, `src/voice/useVoiceTurns.ts` owns turn-taking: the mic opens only after Alex's audio ends. Captions are timed to playback by `reveal.ts` and split into pages by `pages.ts`.
- **Storage and accounts (optional; required on Vercel):** `app/db.py` is the storage seam (Mongo repos for users, auth sessions, profiles, finished interviews, live interviews and rate limits, plus in-memory fakes for tests). With Mongo, `store.py` keeps interviews in progress in `live_interviews`: each request loads one (`InterviewSession.snapshot` / `restore`, fresh model clients), runs the turn and saves it back with a version check (`SessionConflict` → 503). This lets any Vercel instance serve any turn. Without Mongo they stay in process memory. Atlas setup: `steps_mongo.md`. `connect()` returns `None` without `MONGODB_URI`; then there are no accounts (`/api/companies` says `"accounts": false`) and `store.py` saves finished interviews as JSON files in `backend/sessions/`, as before. `app/security.py` holds per-IP rate limits (shared through Mongo), the Origin check, API security headers and the audit log; the root `vercel.json` deploys both services (backend on `/api`, Vite frontend for the rest) and holds the frontend security headers. `app/auth.py` does Argon2 hashing, the `httpOnly` cookie `ai_interview_session` (only its SHA-256 is stored) and a failed-login limiter. Guests keep the profile in `sessionStorage`; signed-in users keep it in Mongo (`stored_profile.py`, CGPA included but never sent to a model).
- **Frontend flow:** `App.tsx`: (Landing, first visit per tab and signed-out only; `landing/landing.ts` remembers it in `sessionStorage`) → (Account, only when accounts are on; Get started opens it on Create account, Sign in on Sign in) → (Profile) → Start → (ResumeReview) → Interview → Report. The circle top-right on Start opens Me (profile page: about you, Past interviews, sign out); History (past interviews, read-only Report) opens from Me. Pure logic lives in its own module with a `*.test.ts` next to it. Design tokens live only in `src/styles/tokens.css`. Light only outside the interview (no `prefers-color-scheme: dark`); only the interview stage is dark (`.theme-dark`). Suggestion inputs use `components/SearchField.tsx`, never `<datalist>`.

## Ask the user before changing

The 4-pillar evaluator, the follow-up rules, the behavioral-only scope of Behavioral mode, and the privacy rules (redaction, uploads and raw resume text never stored, live interviews auto-deleted 2 h after the last turn, CGPA never sent to a model), and the auth rules (Argon2 hashing, hashed cookie tokens, generic login errors, the login limiter), and the request safety in `app/security.py` (rate limits, Origin check, security headers, interview ownership).
