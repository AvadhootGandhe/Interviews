# Handoff: Resume mode (work in progress)

Read `.agents/skills/ai-interview-project/SKILL.md` first: it holds the product rules, the architecture, how to run and test, and the lessons learned. This file covers only the **Resume mode** work: the plan, what is done, and what is left.

## What Resume mode is (the user's request and decisions)
- A second interview mode next to **Behavioral mode**. Behavioral mode stays strictly behavioral (never technical) and is unchanged.
- The candidate uploads a **PDF resume** (PDF only, 5 MB or less, 10 pages or fewer). The app parses it and shows a **review screen** where items can be unticked. Then Mike deep-dives into the resume items (experience, projects, leadership) **technically and behaviorally**.
- The **candidate picks the mix**: More technical / Balanced / More behavioral.
  - Leadership items always open behaviorally.
  - Balanced alternates item by item.
- **30 minutes**, same structure as Behavioral mode: intro → resume item → follow-ups → next item → … → last question → "Do you have any questions for me?" → close → feedback.
- **Unchanged and must stay unchanged without asking the user:**
  - the two-agent design;
  - the **4-pillar evaluator logic** (trustworthiness, clarity, correctness, depth);
  - the follow-up policy `backend/app/interview/policy.py::next_step` (min 1 probe per main question, max 2 when weak, derived questions, final window, candidate questions, close);
  - the no-number report.
- **Privacy:** contact details (email, phone, links) are redacted before any model sees the resume. Resumes are kept in memory only (2 h TTL) and never written to disk.

Full approved plan text: `~/.claude/plans/i-want-to-create-compressed-walrus.md` (latest section, "Resume mode").

## Done (implemented and tested)
**Backend** (`cd backend && .venv/bin/python -m pytest`: **89 passed**; the 71 behavioral tests are unchanged and still pass):
- `requirements.txt`: added `pypdf`, `python-multipart` (installed in `.venv`).
- `app/resume/extract.py`: PDF checks and text extraction (`ResumeFileError` with HTTP status: 413 too big, 415 not a PDF, 422 unreadable, too long, scanned or no text), plus `redact()` (email, phone, links; keeps year ranges and numbers).
- `app/resume/parse.py`: `ResumeParser(llm).parse(text) -> Resume`. One model call via the LLM seam, Pydantic-validated, retried once. Ids are set by the server, at most 20 items and 8 bullets each.
- `app/resume/store.py`: `ResumeStore`, in memory with a TTL.
- `app/resume/plan.py`:
  - `TechnicalReference` matches resume skills to technical topics by alias, with synonyms (postgres → PostgreSQL, k8s, React.js, Node, Golang and so on).
  - `opening_angle()` implements the mix rules.
  - `build_resume_block()` returns an ordered `ReferenceBlock` (one topic per selected item, in resume order) with per-item reference questions and the resume `context`.
- `scripts/build_technical_reference.py` writes `data/technical_reference.json` (2.5 MB, already built): 394 technical topics with aliases and level-tagged sample questions, plus 150 project deep-dive references. Behavioral mode never uses it.
- `app/question_bank.py`: `ReferenceBlock` gained `mode`, `ordered`, `context` and `angles`; `QuestionBank.bank_questions(competency, level)`.
- `app/interview/session.py`: `_next_topic` follows `block.ordered`; `export()` includes `mode`.
- `app/interview/interviewer.py`: `RESUME_SYSTEM_PROMPT`, `RESUME_INSTRUCTIONS` (greeting, next item with angle, derived, no-items-left), `RESUME_FINAL_FROM_REFERENCE`, `ANGLE_TEXT`; `render_instruction(..., mode)`.
- `app/interview/evaluator.py`: resume mode **adds the resume as context** (`_RESUME_CONTEXT`). The 4-pillar prompt and logic are unchanged.
- `app/interview/report.py`: `Reporter(..., mode)`. In resume mode "skills to improve" may be technical or behavioral.
- `app/config.py`: `RESUME_MODEL` (defaults to the evaluator model) and `technical_reference_file`.
- `app/main.py`:
  - `POST /api/resume` (multipart `file`) returns `{resume_id, resume}`.
  - `POST /api/sessions` accepts `mode`, `resume_id`, `item_ids` and `mix`; resume mode returns 422 if the resume is unknown or expired, or no items are selected.
  - `create_app(..., resume_llm=, tech=)` for tests.
- Tests: `tests/pdf_util.py` (builds real PDFs, plus a sample resume), `tests/test_resume_extract.py`, `test_resume_parse.py`, `test_resume_plan.py`, `test_resume_api.py`.

**Frontend** (`npx tsc --noEmit` clean, `npm test` **33 passed**, `npm run build` OK):
- `src/api.ts`: resume types, `uploadResume(file)` (FormData; JSON header only for string bodies), and `start(params: StartParams)` with mode, resume_id, item_ids and mix.
- `src/startInterview.ts`: shared helper (audio unlock, mic, `api.start`, `SavedSession`), used by Start and Review.
- `src/components/Segmented.tsx`: iOS segmented control (radio group, arrow keys).
- `src/components/UploadCard.tsx`: drop or choose a PDF; idle, reading, done and error states.
- `src/pages/Start.tsx`: a **Behavioral | Resume** switch; Resume shows the upload card and a "Review resume" button.
- `src/pages/ResumeReview.tsx`: grouped items with check circles (Experience, Projects and Leadership preselected), the mix control, the voice switch, Start, and "Use a different resume".
- `src/App.tsx`: the review step between Start and Interview, keeping form values when going back.
- `src/pages/Interview.tsx`: the header meta shows "Resume".
- `src/session.ts`: `mode`.
- `src/styles/start.css`: segmented, upload, spinner, review and pick styles.

**Stand-in test stack** (no API keys): `.agents/skills/ai-interview-project/scripts/fake_server.py` now includes a scripted resume parser and Mike's resume-mode lines.

**Verified in a browser** (headless Chrome against the stand-ins; no real microphone used):
- A scanned PDF shows "This PDF has no readable text…".
- Upload → review: Education unticked by default; unticking an item and picking "More technical" work.
- Interview order: intro → "Backend Engineer at Acme Payments (2022 - 2024)", technical angle → probe → "Placement Portal…" → probe → last question → "any questions for me?" → close. No page errors.

## Remaining (in priority order)
1. **Bug: resume-mode final-question fallback.** When every selected item is already used, the final question falls back to `session._start_bank` with the payload text *"Choose one behavioral question yourself…"*. That is behavioral wording in Resume mode (seen in the browser run: the last question was a generic behavioral one). Fix: when `block.mode == "resume"`, use a resume-aware fallback for the final question, for example "ask about a part of their resume not covered yet". Add a session test.
2. **Look at the screenshots** (desktop and mobile) of the Start page in Resume mode, the upload states, the review page and the interview. Fix any visual issues. Then update `frontend/visual-evidence/visual-evidence.json` using the ui-taste verification script (`.agents/skills/ui-taste/scripts/verify-visual-evidence.mjs`).
3. **Docs:**
   - `README.md`: add a Resume mode section (upload, privacy, `RESUME_MODEL`, `scripts/build_technical_reference.py`).
   - `backend/.env.example`: add `# RESUME_MODEL=`.
   - **Project skill** `.agents/skills/ai-interview-project/SKILL.md`: rule 1 must say "Behavioral mode: never technical; Resume mode: technical + behavioral, anchored in the resume". Add `app/resume/*`, `technical_reference.json` and the review step to the architecture map. Note how to test resume mode with the stand-ins (`backend/tests/pdf_util.py` can generate a sample resume PDF).
4. **Optional test coverage:** frontend has no unit tests for `Segmented`, `UploadCard` or `ResumeReview` (only the pure voice/motion modules are tested). Add an e2e step for "Use a different resume" keeping the form on mobile (it was written but not run).
5. **Real-key check (the user):** add `ANTHROPIC_API_KEY` (and optionally `DEEPGRAM_API_KEY`) in `backend/.env`, upload a real resume, and judge parsing quality and question depth.

## How to run and test quickly
- Backend tests: `cd backend && .venv/bin/python -m pytest`.
- Frontend: `cd frontend && npm test && npx tsc --noEmit && npm run build`.
- Stand-in stack and smoke test: see "Test" in the project skill. Port 8000 is used by VS Code on this machine, so the stand-ins use 8765 (backend) and 9123 (fake Deepgram), with `API_PROXY=http://127.0.0.1:8765 npx vite --port 5173`.
- **Do not use the user's real microphone for testing.** Browser tests inject a simulated mic.
