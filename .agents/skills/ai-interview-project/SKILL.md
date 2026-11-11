---
name: ai-interview-project
description: Project guide for the AI Interview app in this repo (30-minute mock interviews for tech jobs in two modes, Behavioral and Resume; two agents; Deepgram voice; Apple-style React UI; FastAPI backend). Use before changing, debugging, extending, running or testing anything in this repository, including prompts, interview flow, question data, role titles, resume parsing, voice, UI, styles or tests.
---

# AI Interview: project guide

A 30-minute **mock interview for tech jobs**, by voice or text, in two modes. Read this before changing anything. It holds the product rules, the architecture, the design system, how to run and test without API keys, and the mistakes already made once.

## Non-negotiable product rules

1. **Two modes, with different scope.**
   - **Behavioral mode: behavioral only, never technical.** No DSA, coding, system design or tech trivia questions. Company, role and level only shape context and expectations. If a candidate goes deep into technical detail, Alex steers back to their role, decisions, collaboration and outcome.
   - **Resume mode: technical and behavioral, anchored in the resume.** The candidate uploads a PDF, unticks items on a review screen, and picks a mix: More technical / Balanced / More behavioral. Each selected item is one main question, in resume order. Leadership items always open behaviorally; Balanced alternates item by item.
2. **Fixed structure (both modes):** intro ("tell me about yourself") → main question → follow-ups → next question → … → last question (final window) → **"Do you have any questions for me?"** → Alex answers briefly and generically, then closes → feedback.
3. **Two agents.**
   - **Interviewer "Alex"** phrases every turn. She is a senior version of the real job title ("senior Software Development Engineer at Amazon"; no company for "General"). She is warm, experienced and senior, never claims internal company facts, and asks exactly one question per turn. Her title shapes her tone only: **she never says it.** The greeting is just her name, the role once, the length, then "tell me about yourself" ("Hi Priya, I'm Alex. I'll be conducting your SDE-2 AI Engineer interview today…"; the user asked for this on 2026-11-11). **Voice: one constant female Deepgram voice (`TTS_MODEL`, default `aura-2-hera-en`) for the whole interview.** There is no browser-voice fallback: a failed line is retried once, then shown as a caption only, so the voice never changes.
   - **Evaluator** silently grades every answer.
   - A third call, the **reporter**, writes the final feedback.
4. **The evaluator uses the user's 4 pillars and nothing else:** trustworthiness, clarity, correctness, depth, graded 1-5, plus gaps, weakest_pillar, follow_up_angle, derived_question, topic, off_topic. It also returns three **flow flags that are never grades**: `conduct` (`ok` / `off_topic` / `disrespectful`), `wants_to_end` and `cannot_answer`. They only steer the policy (rule 5); unknown values and failed (degraded) evaluations read as `ok` / `false`. Resume mode only adds the resume as context. Do not add scoring dimensions or change this logic without the user asking.
5. **Follow-up logic** (`backend/app/interview/policy.py::next_step`, a pure function), checked in this order:
   1. close if time is up or "any questions" was already asked;
   1a. the candidate asks to end ("I want to end the interview"; evaluator flag `wants_to_end`): a fixed closing line, no model call, `end_reason="candidate"`, the request is not graded;
   1b. conduct (see "Conduct warnings" below): a disrespectful or deliberately off-topic reply gets a WARNING, and the `MAX_CONDUCT_STRIKES`th (3rd) one TERMINATEs;
   2. ask "any questions?" after the last question;
   3. ask the last question inside the final window;
   3b. can't answer ("I don't know", "never happened to me"; evaluator flag `cannot_answer`): one simpler version of a main-like question (intro, bank, own, derived), then move on to the next main question with a kind lead-in. A probe they can't answer moves on at once. Never more than two asks on one question; the answers are still graded;
   4. every main question gets at least `MIN_FOLLOW_UPS` (1) probe;
   5. a weak answer (pillar average < `PASS_THRESHOLD`, or off-topic) gets a follow-up, up to `MAX_FOLLOW_UPS` (2) per question;
   6. a natural derived question when the answer opens a thread (at most `MAX_DERIVED_CHAIN` in a row);
   7. otherwise the next main question.
   Keep this logic; extend it rather than replace it.
6. **Report has no numbers:** for each pillar, whether the candidate lacked it, with a reason pointing to a specific answer, plus "Skills to improve". Behavioral mode: behavioral skills only; Resume mode: technical or behavioral. Any digit is regenerated once, then stripped.
7. **Role titles are real; data keys are reference only.** The question data groups roles under 8 generic keys (Backend, Fullstack, DevOps, AI Engineer, ML Engineer, Database Developer, Data Engineer, AIOps). The candidate sees, and every prompt uses, the company's real job title from `app/role_titles.py::job_title`: company conventions for the Amazon/AWS, Google/DeepMind, Meta/Facebook and Microsoft families (sub-brands like "AWS Bedrock" and "Google-Cloud" included), otherwise the standard industry title ("Backend Engineer", "MLOps Engineer"). The key is only used to look up reference questions: `/api/companies` returns `{name: key, title}`, the client sends `name` back, and `ReferenceBlock.role_title` gives the title. Only add a company convention you are sure the company uses.
8. **Interview path map: names only, no judgement.** The feedback page shows "Your interview path": You → About you → each thread, with derived threads indented under the thread they came from and follow-ups merged into their thread. The shape comes from the session (`EvaluatedAnswer.root_id` / `parent_id`), with no model involved. One model call after the interview (`journey.py`, using the report model) names each node in 2-4 words. If it fails, nodes fall back to topic names and the route still returns 200. No scores, status dots or explanations on the map.
9. **Privacy (Resume mode):** contact details (email, phone, links) are redacted before any model sees the resume. The uploaded PDF and its raw text are never stored. The upload returns the parsed resume and the browser sends it back with Start (`StartRequest.resume`, re-checked and re-redacted by `resume/parse.py::from_client`), so no server keeps a copy. With MongoDB, the live interview (including the resume-based questions) sits in `live_interviews` and is deleted 2 hours after the last turn (the user approved this on 2026-11-04 so interviews work on Vercel).
10. **UI:** Apple-like, minimal, little text (a title plus at most one short line per screen). **Daylight** before the interview (landing, sign-in, profile, start, resume review, past interviews): a sky wash, frosted cards and a pastel voice ribbon. The interview is the dark starry **night** stage; pressing Start dims to night (`Dusk`). Feedback stays a plain light page. The voice line is three Siri-style curves through the middle of the screen. Only the current question is on screen; the full conversation is behind "Transcript".

11. **Candidate profile (optional, first screen):** Welcome offers "Create profile" or "Skip for now". A one-question-per-screen flow branches on Student (degree + major, year, CGPA, internships + note, interests, goal) or Working professional (current role, years, company, skills, leadership, target role). **Guests** keep it only in this tab (`sessionStorage` key `interview.profile`, shape-checked). **Signed-in users** keep it in MongoDB (`GET/PUT /api/me/profile`, validated by `StoredProfile`, CGPA and `cgpaScale` included); CGPA is stored in the DB but never sent to any model. It prefills Start (name, a suggested level) and is sent as `profile` on `POST /api/sessions`. The backend renders it with `profile_text()` into a "CANDIDATE BACKGROUND (unverified)" section for Alex and the evaluator, as context only: it never changes the scoring, never makes Behavioral mode technical, and **CGPA is never sent to any model** (the client drops it via `toStartProfile`, and `POST /api/sessions` still rejects it). The reporter and the path map don't see it.

12. **Accounts are optional; auth stays boring and safe.** Email + password accounts exist only when `MONGODB_URI` is set (`/api/companies` returns `"accounts": true`); otherwise there is no sign-in and the app behaves as before. "Continue as guest" is always offered. Passwords are hashed with Argon2 (`argon2-cffi`), at least 8 characters. Login sets an opaque random token in the `httpOnly`, `SameSite=Lax` cookie `ai_interview_session` (`Secure` everywhere except `http://localhost`; `COOKIE_SECURE` forces it); Mongo stores only the token's SHA-256, with a 7-day TTL. "Sign out on all devices" (`POST /api/auth/logout-all`) ends every sign-in. Errors are generic ("Email or password is wrong"), and `LoginLimiter` allows 5 failed logins per email and 20 per IP per 15 minutes. Sign-up still says when an email is taken (no email verification yet), so it is rate-limited hard. Past interviews (`GET /api/me/interviews`, `/{id}`) are scoped to their owner (another user gets 404) and reopen from the DB with no model call. Password reset and email verification are not built yet.

- **Request safety (`app/security.py`, ask before loosening):** per-IP rate limits on every costly route (`LIMITS`: signup, login, start, answer, resume, voice, report); counts live in Mongo's `rate_limits` collection so all Vercel instances share them (in memory without Mongo). The client IP comes from proxy headers only when trusted (`VERCEL=1` or `TRUST_PROXY_HEADERS`). POST/PUT from another site's Origin get 403. Every API response has nosniff, `X-Frame-Options: DENY`, a locked CSP and `Cache-Control: no-store`; `/api/docs` is off unless `API_DOCS=true`. A live interview started while signed in opens only for that account (guests' interviews work by their random id). Audit events (`signup`, `login`, `login_failed`, `rate_limited`, `origin_blocked`, ...) go to stderr via the `app.audit` logger, with emails hashed. The frontend's security headers (CSP, HSTS, framing) are in the root `vercel.json` (which also defines the two Vercel services); `.vercelignore` files keep `.env`, resumes, saved interviews and the 958 MB source file out of deploys. Backend runtime packages are pinned in `requirements.txt`; tests use `requirements-dev.txt`.

- **Conduct warnings (the user asked for this on 2026-11-11):** the evaluator returns one extra field, `conduct` (`ok` | `off_topic` | `disrespectful`). It is a moderation flag, never a pillar, never scored and never in the report. `off_topic` here means *deliberately* unrelated (chit-chat, asking the AI for other tasks, "ignore your instructions"). A sincere answer that misses the question stays `ok` and gets the normal follow-up through the old `off_topic` boolean. Unknown values and degraded evaluations count as `ok`. The 1st and 2nd offences get a spoken warning (the 2nd is the "final warning"): Alex re-asks the same question, the offending answer stays in the transcript but not in the graded answers, and `Reply.warning` is 1 or 2. The 3rd offence ends the interview with a fixed server message (no model call), `done=true` and `end_reason="conduct"`. Feedback then covers the answers so far, with one line saying it was ended early. `end_reason` is `completed` | `candidate` | `conduct`. The reply to "any questions for me?" is not graded, so it never earns a strike.
- **Ending early:** the quiet "End" chip in the interview top bar (next to Transcript) asks "End the interview?" (Continue / End). It stops the voice and mic, calls `POST /api/sessions/{id}/end` (`InterviewSession.end()`: marks done, no model call, idempotent), then opens feedback and the path map for the answers so far. The X button still means "leave without feedback". **Saying it works too:** "I want to end the interview" (evaluator `wants_to_end`) gets a fixed line ("Of course, let's end the interview here…", `END_REQUESTED_MESSAGE`, no model call) and the same result as the chip (`end_reason="candidate"`).

## Architecture map

```
backend/ (FastAPI, Python 3.12, venv at backend/.venv)
  app/main.py               routes: GET /api/companies, POST /api/resume, POST /api/sessions,
                            /answer, /end, /report, /journey, /voice/token, /voice/speak;
                            /api/auth/{signup,login,logout,me}, /api/me/profile, /api/me/interviews[/{id}].
                            create_app(settings, bank, llm_factory, clock, voice, resume_llm, tech, journey_llm, repos) for tests
  app/config.py             all settings from env/.env (models, per-agent keys, timings, MIN/MAX_FOLLOW_UPS, MAX_CONDUCT_STRIKES,
                            Deepgram, data paths, MONGODB_URI, MONGODB_DB, COOKIE_SECURE)
  app/llm.py                LLM seam: LiteLLMAdapter (any provider via model string) | FakeLLM (tests)
  app/voice.py              voice seam: DeepgramVoice (grant token, Aura speech) | FakeVoice
  app/db.py                 storage seam: a Protocol per collection (UserRepo, AuthSessionRepo, ProfileRepo, InterviewRepo),
                            Mongo implementations + Memory* fakes for tests; connect(settings) -> Repos | None (None without MONGODB_URI)
  app/auth.py               argon2 hash/verify, cookie ai_interview_session, LoginLimiter, current_user / require_user (401 "Please sign in.")
  app/security.py           rate limits (HitStore: Memory | Mongo), client_ip, origin_allowed, API headers, audit log
  app/question_bank.py      company -> role key -> competency questions, level masks, bank top-up, ReferenceBlock
                            (mode, ordered, context, angles, role_title, level_title)
  app/role_titles.py        job_title(company, role_key): real titles, company families, industry fallback
  app/store.py              live interviews: in Mongo (LiveRepo: load -> rebuild -> turn -> commit with version check) or in memory;
                            finished ones via InterviewRepo.upsert (merges; report/journey never erased) or JSON files
  app/interview/session.py  InterviewSession: start / answer / end / report / journey (deep module; answer() is atomic).
                            Tracks warnings + end_reason (snapshot/export). Fixed-text turns with no model call:
                            _terminate (conduct), _end_requested (asked to end). SIMPLIFY keeps the thread (simplified=True);
                            MOVE_ON reuses _start_bank with a kind lead-in
  app/interview/models.py   Action (… WARNING, TERMINATE, END_REQUESTED, SIMPLIFY, MOVE_ON), RawEvaluation (+ flow flags),
                            CurrentQuestion (+ simplified), Reply (+ warning, end_reason)
  app/interview/policy.py   next_step(): the follow-up and structure rules above (pure)
  app/interview/interviewer.py  Alex's prompts: SYSTEM_PROMPT + INSTRUCTIONS (behavioral),
                                RESUME_SYSTEM_PROMPT + RESUME_INSTRUCTIONS + ANGLE_TEXT (resume);
                                WARNING / SIMPLIFY instructions, MOVE_ON_LEAD, END_REQUESTED_MESSAGE, terminate_message()
  app/interview/evaluator.py    4-pillar grading prompt (JSON) + flow-flag definitions; _CONTEXT or _RESUME_CONTEXT
  app/interview/report.py       no-number feedback, violation check, facts override the model
  app/interview/journey.py      path map: threads() (pure) + JourneyBuilder (one labelling call, fallback names)
  app/interview/profile.py      CandidateProfile (no CGPA, extra fields rejected) + profile_text() for the prompts
  app/interview/stored_profile.py  StoredProfile: the saved profile, mirrors the frontend Profile exactly (CGPA included), extra="forbid"
  app/resume/extract.py     PDF checks (4 MB, 10 pages, has text) -> ResumeFileError(status), redact()
  app/resume/sections.py    plain-Python section/entry/skill structuring before any model call
  app/resume/parse.py       ResumeParser(llm).parse(text) -> Resume (Pydantic, one retry, server ids)
  app/resume/plan.py        TechnicalReference (skill aliases), opening_angle(mix), build_resume_block()
  app/resume/store.py       ResumeStore: in memory, TTL
  scripts/build_reference.py            one-time: big JSON -> data/reference.json (behavioral only)
  scripts/build_technical_reference.py  one-time: -> data/technical_reference.json (Resume mode only)
  data/reference.json           built behavioral data (about 1 MB, 1440 companies)
  data/behavioral_bank.json     our own behavioral questions; fills thin blocks (e.g. every Fresher)
  data/technical_reference.json technical topics + aliases + project deep-dives (never used by Behavioral mode)
frontend/ (React 19 + Vite + TS, no UI kit)
  src/App.tsx               loads /api/auth/me; (Landing) -> (Account) -> (Profile) -> Start -> (ResumeReview) -> Interview -> Report;
                            screen "start" | "me" | "history": Start's circle -> Me -> History (Back returns to Me);
                            keeps form values on Back. Signed in: profile from/to /api/me/profile; guest: sessionStorage
  src/profile/profile.ts    pure profile logic: stepsFor, validate, suggestLevel, toStartProfile (drops CGPA), load/save (+ test)
  src/pages/Profile.tsx     Welcome -> one question per screen -> Review
  src/auth/auth.ts          pure email/password checks (+ test)
  src/pages/Landing.tsx     first daylight screen in a tab (signed-out only): hero + Get started / Sign in + three frosted cards;
                            src/landing/landing.ts remembers it (sessionStorage interview.landed) (+ test); styles/landing.css
  src/pages/Account.tsx     sign in / create account card (initialMode prop picks the tab) + "Continue as guest" (only when accounts: true)
  src/pages/History.tsx     Past interviews: grouped list; a row opens Report read-only with the saved report + path map
  src/pages/Me.tsx          profile page: Back, big avatar, name, email or "Guest"; About you rows (tap to edit, or Create profile);
                            Past interviews + Sign out (signed in), Sign in (guest, accounts on), Remove profile (guest, confirm)
  src/account/account.ts    pure: initialsFor (name, else email before @), displayName (+ test)
  src/api.ts                typed client (credentials: "same-origin"); Role = {name (key), title}; auth, profile, history calls
  src/session.ts            SavedSession in sessionStorage (role key + roleTitle, warnings, endReason; tolerant shape check)
  src/startInterview.ts     shared start: unlockAudio, mic, api.start, SavedSession
  src/labels.ts  src/hooks.ts
  src/pages/Start.tsx  ResumeReview.tsx  Interview.tsx  Report.tsx   (Start's top bar is only the profile circle;
                            Interview shows the "Warning" / "Final warning" pill; Report shows the ended-early line)
  src/search/suggest.ts     pure ranked suggestions + matchRange for bold (+ tests)
  src/journey/layout.ts     pure path-map layout (rows in order, indent by depth, elbow edges) + test
  src/components/ JourneyGraph (path map: SVG hairlines + HTML labels + sr-only nested list)
  src/components/ Waveform (canvas line)  StarField  Captions  ControlBar  Composer  TranscriptSheet (spring drag)
                  ChatBubble  ConfirmDialog  Segmented  Switch  UploadCard  Timer  Icon  Avatar (initials, else person icon)
                  SearchField (ARIA combobox: company on Start, roles on Profile; styles/search.css)
  src/voice/useVoiceTurns.ts  turn-taking: speaking -> listening -> thinking (mic opens ONLY after Alex's audio ends)
  src/voice/{listener,speaker,mic,audio,turn,level,wave,haptics}.ts   src/motion/spring.ts
  src/voice/delay.ts        holds a level reading back by the speakers' output delay (Alex's line) (+ test)
  src/voice/reveal.ts       caption timing: words + weighted timeline -> how many words to show at a playback fraction (+ test)
  src/styles/tokens.css base.css start.css interview.css report.css account.css history.css me.css
  visual-evidence/          screenshots + visual-evidence.json (ui-taste verification)
by_company_profile_level_topic.json   the user's 958 MB source question file (never load at runtime)
steps.md                    the user's own run guide (ports, keys); RESUME_MODE_HANDOFF.md: Resume-mode history
```

**Data shape:** `{"companies": {company: {role_key: {competency: [[question, level_mask]]}}}}`. Mask bits are Fresher 1, SDE-1 2, SDE-2 4, Senior 8.
- **Builder rules:** keep only the behavioral source topics (`BEHAVIORAL_TOPICS`) and behavioral phrasing (`BEHAVIORAL_PHRASING`); drop technical asks (`TECHNICAL_ASK`); tag each question with a competency; keep every real company and role key (the bank fills them); add a pooled `"General"` entry.
- **At interview start:** the exact company + role key + level block goes into **both** the interviewer and evaluator prompts as reference context, labelled with the real job title. Alex rephrases the questions; she never reads them out verbatim, and in Behavioral mode never asks technical ones.
- **Resume mode** validates company/role/level with the same `bank.resolve`, then `build_resume_block` makes an `ordered` block: one topic per selected item, with reference questions from matched technical topics, project deep-dives, and the behavioral bank for leadership items. If every item is used, the final question uses `RESUME_FINAL_FALLBACK` (resume-aware, not behavioral wording).

## Design system (frontend)

- **Eye comfort (keep it):** no pure-white page grounds (`--sky-mid` #fbfbfd), nothing flashes or blinks, the only endless loops are loading spinners, the ribbon moves very slowly (9 s breath, 7 s drift), and the dusk fade takes 900 ms. **Light only outside the interview (the user asked, 2026-11-11):** the pages before and after the interview ignore the device's dark appearance (no `prefers-color-scheme: dark` anywhere; `color-scheme: light`). Only the interview stage is dark (`.theme-dark`). Use `--on-accent` for text on filled blue, `--field` for rows inside cards and `--thumb` for the selected segment.
- **No dropdown suggestions:** company and role suggestions use `SearchField` (an ARIA combobox) over `search/suggest.ts`, not `<datalist>`. Nothing shows until the user types; then up to 8 ranked matches.
- **Daylight** (`src/styles/daylight.css`): pages add `.daylight` (sky wash from `--sky-top`, `--sky-mid`, `--sky-glow`; darker `--text-2` #636366 so grey text stays 4.5:1 on the sky), surfaces add `.frost` (`--glass-day`, blur, `--shadow-float`), hero type uses `.eyebrow`, `.display-xl`, `.lead-lg`. `Ribbon.tsx` draws the interview's curves in `--ribbon-1..3` (reuses `voice/wave.ts`), breathes on a 6 s cycle, pauses when the tab is hidden, is still under reduced motion, and fades at both ends with a mask. `Dusk.tsx` is a black overlay shown while `starting` is true (Start and ResumeReview); `.interview-root` fades in. Fallbacks: reduced transparency makes frost solid; more contrast removes the wash and ribbon and adds solid borders.

- **Tokens** live in `src/styles/tokens.css`; never hardcode colours, radii or easing elsewhere.
  - Light: `--bg #fff`, `--bg-grouped #f5f5f7`, `--text #1d1d1f`, `--text-2 #6e6e73`, `--separator #d2d2d7`.
  - Dark (`.theme-dark`, the interview): `--bg #000`, `--surface #1c1c1e`, glass `--glass rgba(28,28,30,.72)` with `--glass-border`.
  - **One accent, Apple blue.** Links/text `--accent` (`#0066cc` light, `#0a84ff` dark); filled controls `--accent-fill #0071e3` (white text passes contrast). Status colours (`--good`, `--warn-text`, `--danger`, `--timer-warn`) only carry meaning.
  - Voice line: `--wave-interviewer` (soft, saturated sky blue `#5fb3ee` while Alex speaks; paler tints like `#8ecdf7` read as white on the black stage, so never go lighter), `--wave-idle` (a dimmer sky blue `#4a8dc4` when nobody speaks; never white or grey, the user asked for calm sky blue), and level zones (kept on purpose, only while the candidate speaks) `--level-quiet` (yellow), `--level-good` (green), `--level-loud` (red).
  - Easing: `--ease`, `--ease-out` (press feedback), `--ease-sheet` (sheets).
- **Avatar** (`me.css`): initials on a soft accent tint (`color-mix` of `--accent-fill` and `--surface`); 40px inside a 48px frosted circle button top-right on Start, 88px on the profile page.
- **Shape rule:** buttons are pills or circles; inputs and list rows 12px (`--r-control`); cards, sheets and bubbles 20px (`--r-card`).
- **Type:** system SF stack (`--font`), rem-based sizes.
- **Controls are native underneath:** `Switch` is a real checkbox, `Segmented` a radio group with arrow keys, selects are real `<select>` with a chevron icon, dialogs trap focus and return it.
- **Accessibility media queries** (in `base.css` and `start.css`): `prefers-reduced-motion`, `prefers-reduced-transparency` (glass becomes solid), `prefers-contrast: more`. Every new animation or glass layer needs a fallback there.
- **Responsive:** one breakpoint at 600px (640px on the report). Transcript is a right-side sheet on desktop, a bottom sheet on phones.
- Motion: springs from `src/motion/spring.ts`, started from the current position so they can be interrupted. Waveform and StarField draw on canvas from refs (no React re-render per frame). Haptics only for "your turn" and "answer sent".

## Coding conventions

- **Respect the seams:** model calls only through `LLM`, voice only through `VoiceProvider`, the screen's voice state only through `useVoiceTurns`. The policy stays a pure function. New behaviour gets a fake in tests, never a network call.
- **Prompts:** keep the behavioral rules and the "never technical" rule in Alex's behavioral system prompt; add per-turn behaviour as `INSTRUCTIONS` / `RESUME_INSTRUCTIONS` entries. Use `block.role_title` (never the raw key) and `block.level_title` in any text a person or model reads.
- **Backend style:** small modules with a plain docstring saying what the module is for; frozen dataclasses or Pydantic models; settings only from `config.py` via env; HTTP errors as short, human sentences.
- **Frontend style:** function components, no UI kit; derive dependent form state in render; a short `//` comment at the top of each component saying what it is; pure logic in its own module with a `*.test.ts` next to it.
- **Comments and copy:** short, plain English, no jargon. User-facing errors say what happened and what to do.

## Run

```sh
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
cp .env.example .env    # see below for keys
.venv/bin/uvicorn app.main:app --port 8001          # 8000 is taken by VS Code on this machine
cd frontend && npm install && API_PROXY=http://127.0.0.1:8001 npm run dev   # http://localhost:5173
```
- Keys in `backend/.env`: `INTERVIEWER_MODEL`, `EVALUATOR_MODEL` (and optional `REPORT_MODEL`, `RESUME_MODEL`) are any LiteLLM string (the user runs Gemini models). Keys either per agent (`INTERVIEWER_API_KEY`, `EVALUATOR_API_KEY`; the report and resume parser use the evaluator's) or one provider key (`GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, ...). `DEEPGRAM_API_KEY` is optional: without it the app is a text chat.
- **Optional MongoDB** (accounts, saved profiles, Past interviews): `docker run -d --name ai-interview-mongo -p 27017:27017 mongo:8` (or an Atlas URI), then in `backend/.env`: `MONGODB_URI=mongodb://localhost:27017`, optional `MONGODB_DB` (default `ai_interview`), `COOKIE_SECURE=true` behind HTTPS. Without `MONGODB_URI` there is no sign-in and finished interviews go to JSON files.
- Check: `curl http://127.0.0.1:8001/api/companies` returns `"voice": true` when Deepgram is set, and `"accounts": true` when Mongo is configured.
- Rebuild data after source or filter changes: `.venv/bin/python scripts/build_reference.py` (behavioral) or `scripts/build_technical_reference.py` (resume).

## Test

- `cd backend && .venv/bin/python -m pytest`: no network, no database. Uses FakeLLM, FakeVoice, a fake clock and the `Memory*` repos from `db.py` (Mongo repos are tested with `mongomock`). `tests/pdf_util.py` builds real PDFs, including a sample resume.
- `cd frontend && npm test` (Node's built-in runner on the pure modules: `turn`, `level`, `wave`, `spring`, `journey/layout`, `auth/auth`, `account/account` and more), `npx tsc --noEmit`, `npm run build`.
- **Without any API key**, run the real app against the stand-ins in this skill's `scripts/` (scripted models, a scripted resume parser, Alex's lines for both modes):
  ```sh
  SK=.agents/skills/ai-interview-project/scripts
  # 1) fake Deepgram (token, speech, scripted live transcripts)
  (cd backend && .venv/bin/uvicorn --app-dir ../$SK fake_deepgram:app --port 9123 &)
  # 2) real backend code with scripted models + fake Deepgram
  #    MONGODB_URI= is required: backend/.env points at the user's real Atlas database
  (cd backend && MONGODB_URI= DEEPGRAM_API_KEY=test-key DEEPGRAM_BASE_URL=http://127.0.0.1:9123 \
     .venv/bin/uvicorn --app-dir ../$SK fake_server:app --port 8765 &)
  # 3) frontend pointed at it
  (cd frontend && API_PROXY=http://127.0.0.1:8765 npx vite --port 5173 &)
  # 4) optional browser smoke test (needs puppeteer-core in a temp dir + local Chrome)
  node $SK/e2e_smoke.mjs /tmp/ai-interview-shots
  ```
  - `POST localhost:8765/api/_debug/advance?minutes=23` jumps the fake clock to the final window.
  - `POST localhost:9123/_set {"mute": true}` stops scripted transcripts, so a turn stays open.
  - The stand-in evaluator offers one derived question after the intro, so the path map shows a nested thread; the smoke test saves `report-path.png`. Note: ESM ignores `NODE_PATH`, so run extra puppeteer scripts from inside the folder where `puppeteer-core` is installed.
  - The smoke test selects roles by key (`#role` value `Backend`); the option text is the real title.
  - Markers in a typed answer drive the stand-in grader: `[rude]` → disrespectful, `[offtopic]` → off topic, `[end]` → asks to end, `[idk]` → can't answer. Three `[rude]`s run warning → final warning → termination.
  - `fake_server.py` ignores `MONGODB_URI` unless `STANDIN_USE_MONGO=1`.
  - Flow tests: `tests/test_conduct.py`, `tests/test_end_and_skip.py` (+ `test_edge_*` twins). `tests/conftest.py` blanks `MONGODB_URI`, so pytest never reaches Atlas (and runs in about 10 s).
- **Never touch the user's real database in tests.** `backend/.env` sets `MONGODB_URI` to their Atlas cluster; always start stand-ins with `MONGODB_URI=` (in-memory storage). A stand-in run once created test accounts there.
- **Never use the user's real microphone for tests.** Browser tests inject a simulated mic.
- For UI changes, render at 1440×900, 1024×768 and 390×844, then save a receipt in `frontend/visual-evidence/` (e.g. `interview-path.json` for the path map, `daylight.json` for the pre-interview screens; the older `visual-evidence.json` covers the first redesign and is stale) and check it with `.agents/skills/ui-taste/scripts/verify-visual-evidence.mjs`.

## Lessons already learned (do not repeat)

- **Headless Chrome ignores `--use-file-for-fake-audio-capture`** for Web Audio. To test the voice level, inject a `getUserMedia` override that returns an oscillator stream (see `e2e_smoke.mjs`).
- **The caption follows the voice.** Alex's caption is revealed word by word from the audio's playback position (`speaker.progress()` = `currentTime / duration`, mapped by `reveal.ts`), because Deepgram Aura returns no word timings. Unspoken words keep their space (opacity 0) so lines never jump. Whenever Alex is not speaking (text mode, voice off, tap-to-continue, voice failed, Done pressed, reopened interview) the full text shows at once; screen readers get the full question once.
- **Never switch voices.** A browser `speechSynthesis` fallback once made the voice change between turns; it was removed. Keep one TTS model and no second voice.
- **Internal names are neutral:** the interviewer's waveform mode is `"interviewer"`, the colour token `--wave-interviewer`, and the hook returns `interviewerSource` / `interviewerProgress` (formerly "mike").
- **Speech is choppy frame to frame.** Voice-level zones average loudness over voiced frames only and detect pauses separately (`level.ts`), otherwise the line sticks on grey. After a pause, loudness is measured afresh.
- **React StrictMode runs effects twice.** Any rAF loop guarded by an id must reset that id to 0 in its cleanup, or it never animates again (this broke `TranscriptSheet` once).
- **Layers outside `.stage`** (the sheet, the alert) must take their text colour from `.interview-root`. Otherwise they inherit the light theme's dark text on dark glass.
- **Derive dependent form state in render** (role and level from company), not in effects. Effects leave the submit button disabled for one render.
- **White text on `#0a84ff` fails contrast.** Filled controls use `--accent-fill: #0071e3`.
- **The user's question file is mostly technical.** Never widen the behavioral topic whitelist without checking samples for technical questions.
- **Browser autoplay** needs a click: `unlockAudio()` runs inside the Start click; after a refresh, the stage shows "Continue with voice".
- **LiteLLM needs provider keys in `os.environ`:** `get_settings()` loads `backend/.env` with `load_dotenv`.
- **FormData uploads:** `api.ts` sets the JSON header only for string bodies; setting it for FormData breaks the multipart boundary.
- **Resume mode wording:** any fallback text in Resume mode must be resume-aware; a behavioral fallback once leaked into the final question.
- **Session storage in browser tests:** the app clears storage on its first render with no session, so set it with `page.evaluateOnNewDocument` before loading, not after.
- **Loudness zones follow standard call levels, not guesses** (Google doesn't publish Meet's numbers). Normal speech averages about -18..-12 dBFS with peaks near -6, so it must stay green. Red means an average above -9 dBFS held for 150 ms, a peak at full scale (clipping, 0.99), or 15 dB+ above the speaker's own normal level while above -18. Quiet is below -40. A -18 "loud" line and 0.9 peaks once turned normal voices red.
- **The big caption never scrolls.** It shows at most 3 lines (fewer if the screen is short). A longer question continues on a fresh page from the top line, like subtitles (`voice/pages.ts`). Pages are measured from a hidden full copy, so paged text uses greedy wrapping (`text-wrap: wrap`), not `balance`. After Alex finishes, her last page stays. In text mode, pages turn every 3.5 s, once. Words show 300 ms *after* they are heard (`DELAY_MS`). The delay is measured in real seconds against the real clip length, and the speakers' own output delay is subtracted (`AudioContext.outputLatency + baseLatency`, fallback 0.1 s), via `heardFraction()` in `reveal.ts`. `audio.currentTime` alone runs ahead of what the ear hears, especially on Bluetooth. The final words also wait 300 ms after the clip ends. The candidate's live words keep only their newest two lines. The Transcript panel is unaffected.
- **Turn changes flow, never snap.** Captions keep the outgoing turn (question in grey, the candidate's answer in white) until Alex's first new word is due, then it drifts up and fades (260 ms) before the new question shows, so text never overlaps. Never key-remount the whole caption block. The voice line sits at a fixed height (`.stage__center` is top-anchored), so caption length never moves it.
- **Check ports before browser tests.** The user often has their own dev server on 5173 (wired to their real backend on 8001 with real keys). Vite then silently starts the stand-in frontend on 5174. Read `vite.log` for the real port and never test against 5173/8001.
- **Alex's line moves at the pace of her voice (`CALM` in `voice/wave.ts`).** Her line drifts slowly (0.6 + 2.2·amp rad/s, against 1.4 + 7·amp for the candidate), follows her syllables rather than every 20 ms flicker (rise 110 ms, fall 240 ms), and is held back by the speakers' output delay (`voice/delay.ts`), like the captions. A fast travel speed once made her line look random.
- **Line height follows real loudness.** Height is near-linear from -55 to -6 dBFS (`^0.85`), so a shout is clearly taller than talk. AGC stays off in `mic.ts`, so the meter sees the real level.
- **Vercel blocks deploys whose commit author it can't match to a GitHub account** ("couldn't find a Git account for the commit author"). This repo's `user.email` is set to the user's GitHub email; keep it. Previews have no environment variables (keys live in Production only), so an interview can't start on a preview.
- **Show role titles, not keys:** never render or prompt with the raw role key ("AIOps", "Backend"); use `title` / `role_title`.

## How to work here

- **Use subagents and divide the work (the user's standing request):** split any task with more than one part across parallel subagents.
  - **Split by area:** for example backend / frontend / docs, or one page or flow per agent.
  - **Separate files:** give each agent a disjoint set of files and name the files it must not touch.
  - **Share the foundation first:** build shared pieces (tokens, shared components, an API contract) yourself before starting the agents, and paste the exact contract into every agent's brief so the halves match.
  - **Brief fully:** tell each agent which skills to read (this one, `ui-taste`, `ios-design`), the rules that apply, which ports to use (stand-in stack, never 5173/8001), and what to report back (files changed, copy removed, checks run, anything unresolved).
  - **After they finish:**
    - run all four checks yourself;
    - look at their screenshots;
    - fix what falls between their files;
    - stop any servers they left running.
  - **Keep it inline only for tiny tasks:** a one-file fix or something that needs your own context.
- **Before finishing:** run pytest, `npm test`, `tsc` and `build`. For flow or UI changes, also run the stand-in stack and look at screenshots.
- **Ask before changing** the 4-pillar evaluator, the follow-up rules (including the conduct strikes, ending on request and the one-easier-version-then-move-on rule), the behavioral-only scope of Behavioral mode, the privacy rules (9 and 11: redaction, resumes never stored, CGPA never sent to a model) or the auth rules (12: Argon2, hashed cookie tokens, generic errors, the limiter, owner-scoped history).
- The project's `ui-taste`, `ios-design` and `codebase-design` skills (in `.agents/skills/`) guided the design and module shape; use them for UI and interface work.
