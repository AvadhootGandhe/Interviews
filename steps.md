# Setup guide (macOS)

A 30-minute mock interview by voice or text. Two parts run side by side:
- the **backend** (Python) on port 8001,
- the **frontend** (the web page) on port 5173.

Every command below is typed in the **Terminal** app. Each step says which terminal to use.

---

## 1. What you need

| Tool | Why | Check it | Get it |
|---|---|---|---|
| Python 3.12 | runs the backend | `python3.12 --version` | `brew install python@3.12` |
| Node 20 or newer | runs the web page | `node --version` | `brew install node` |
| Chrome (or Edge) | open the app, use the mic | — | google.com/chrome |
| Docker Desktop | **only** for accounts (step 5) | `docker --version` | `brew install --cask docker`, or docker.com |

No Homebrew? Install it from https://brew.sh first.

## 2. Open the project folder

Open Terminal and go to the project:

```sh
cd ~/Interview
```

All paths below start from this folder.

## 3. Set up the backend (once)

**Terminal 1:**

```sh
cd ~/Interview/backend
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
```

This makes a private Python folder (`.venv`) and installs what the backend needs.

## 4. Add your keys

Copy the example settings file:

```sh
cd ~/Interview/backend
cp .env.example .env
open -e .env
```

Replace what is in `.env` with this, then paste in your keys:

```
INTERVIEWER_MODEL=gemini/gemini-flash-lite-latest
EVALUATOR_MODEL=gemini/gemini-flash-latest

INTERVIEWER_API_KEY=your-gemini-key-1   # Alex, the interviewer
EVALUATOR_API_KEY=your-gemini-key-2     # grading, feedback and resume reading

DEEPGRAM_API_KEY=your-deepgram-key      # optional: voice
```

- **Gemini keys:** free at https://aistudio.google.com ("Get API key").
- **Only one Gemini key?** Delete the two `..._API_KEY` lines above and add `GEMINI_API_KEY=your-key`.
- **Optional:** `REPORT_MODEL=` (feedback) and `RESUME_MODEL=` (resume reading). Both default to `EVALUATOR_MODEL`.
- **Deepgram key:** https://console.deepgram.com. Without it the app still works, but as a text chat only.
- **Never commit or share `.env`.** It holds your secret keys.

## 5. Database and accounts (optional)

Skip this step if you don't need sign-in.

| | With a database | Without |
|---|---|---|
| Sign in | Create account / Sign in, or "Continue as guest" | Guest only, no sign-in screen |
| Profile | Saved to your account (your CGPA is stored but never sent to the AI) | Not saved |
| Past interviews | Listed in the app | Saved as JSON files in `backend/sessions/` |

Password reset is not available yet.

**Option A: Docker (on your Mac).** Open Docker Desktop and wait until it says it is running. Then, once:

```sh
docker run -d --name ai-interview-mongo -p 27017:27017 mongo:8
```

Later (after a restart of your Mac) you only need:

```sh
docker start ai-interview-mongo     # start it
docker stop ai-interview-mongo      # stop it
```

**Option B: MongoDB Atlas (in the cloud).** Make a free cluster at https://www.mongodb.com/atlas, allow your IP address, and copy its connection string (`mongodb+srv://...`).

**Then add to `backend/.env`:**

```
MONGODB_URI=mongodb://localhost:27017   # or your Atlas string
MONGODB_DB=ai_interview                 # optional, this is the default
# COOKIE_SECURE=                       # unset: Secure everywhere except http://localhost
```

> Once `MONGODB_URI` is set, the database **must be running** or the backend won't start.

## 6. Set up the frontend (once)

**Terminal 2:**

```sh
cd ~/Interview/frontend
npm install
```

## 7. Start everything

| Terminal | What | Command |
|---|---|---|
| any | Database (only if you did step 5A) | `docker start ai-interview-mongo` |
| 1 | Backend | see below |
| 2 | Frontend | see below |

**Terminal 1: backend.** Port 8000 is taken by VS Code on this Mac, so use 8001.

```sh
cd ~/Interview/backend
.venv/bin/uvicorn app.main:app --port 8001
```

**Terminal 2: frontend.**

```sh
cd ~/Interview/frontend
API_PROXY=http://127.0.0.1:8001 npm run dev
```

Open **http://localhost:5173** in Chrome. Allow the microphone when asked.

Leave both terminals open while you use the app.

## 8. Check it works

In a third terminal:

```sh
curl http://127.0.0.1:8001/api/companies
```

Look near the end of the reply:
- `"voice": true` means the Deepgram key works.
- `"accounts": true` means the database is connected.

## 9. Use the app

1. **Sign in:** create an account, sign in, or choose "Continue as guest".
2. **Profile (optional):** fill in your details so the questions fit you.
3. **Pick a mode:**
   - **Behavioral:** choose company, role and level. Behavioral questions only.
   - **Resume:** upload a PDF (4 MB max, 10 pages max), check the review screen, pick the mix (More technical / Balanced / More behavioral).
4. **Start interview** and answer Alex by voice. She speaks first; your mic opens when she stops.
5. Tap **End** in the top bar at any time (or let the 30 minutes run out) to see your feedback.
6. **Your profile:** tap the circle at the top right of the home screen. There you can edit your details, open **Past interviews** (signed in only) and **Sign out**.

## 10. Stop and restart

- **Stop the app:** press `Ctrl+C` in Terminal 1 and Terminal 2.
- **Stop the database:** `docker stop ai-interview-mongo`.
- **Changed `.env`?** Restart the backend (`Ctrl+C`, then the step 7 command again). It reads `.env` only at startup.

## 11. Run the tests

No keys and no database needed.

```sh
cd ~/Interview/backend && .venv/bin/python -m pytest
cd ~/Interview/frontend && npm test && npx tsc --noEmit && npm run build
```

Run one file or one test:

```sh
cd ~/Interview/backend
.venv/bin/python -m pytest tests/test_policy.py -q
.venv/bin/python -m pytest tests/test_policy.py::<test_name> -q

cd ~/Interview/frontend
node --test src/journey/layout.test.ts
```

## 12. Try it without any API keys

A practice setup with fake voice and scripted answers. It uses other ports (9123, 8765, 5174), so it won't touch your real app. Use three terminals:

```sh
# Terminal A: fake Deepgram
cd ~/Interview/backend
.venv/bin/uvicorn --app-dir ../.agents/skills/ai-interview-project/scripts fake_deepgram:app --port 9123
```

```sh
# Terminal B: backend with scripted answers
cd ~/Interview/backend
DEEPGRAM_API_KEY=test-key DEEPGRAM_BASE_URL=http://127.0.0.1:9123 \
  .venv/bin/uvicorn --app-dir ../.agents/skills/ai-interview-project/scripts fake_server:app --port 8765
```

```sh
# Terminal C: frontend
cd ~/Interview/frontend
API_PROXY=http://127.0.0.1:8765 npx vite --port 5174
```

Open http://localhost:5174.
- Accounts here live in memory and vanish on restart (unless you also set `MONGODB_URI`).
- To try it with no sign-in at all, start Terminal B with `STANDIN_ACCOUNTS=off` in front.
- "Port already in use"? A practice setup is already running. Use it, or stop it first.

## 13. Rebuild the question data (rarely)

Only needed if the source question files or filters change:

```sh
cd ~/Interview/backend
.venv/bin/python scripts/build_reference.py             # Behavioral mode
.venv/bin/python scripts/build_technical_reference.py   # Resume mode
```

## 14. If something goes wrong

| Problem | Fix |
|---|---|
| "address already in use" | Another app has the port. Use another one, e.g. `--port 8002`, and the same port in `API_PROXY`. |
| Resume upload or grading fails with a JSON error | The model ran out of reply space. Raise `max_tokens` (now 1500) in `backend/app/llm.py`. |
| No voice, text chat only | Check `DEEPGRAM_API_KEY` in `backend/.env`, restart the backend, check step 8. |
| Changed `.env`, nothing happened | Restart the backend. |
| No sign-in option, or can't sign in | `MONGODB_URI` is missing or the database is off. Do step 5, restart the backend, check `"accounts": true`. |
| Backend won't start: "Could not reach MongoDB" | `MONGODB_URI` is set but the database is off. Run `docker start ai-interview-mongo`, or remove `MONGODB_URI` to run without accounts. |
| `docker`: "Cannot connect to the Docker daemon" | Open Docker Desktop and wait until it is running. |
| Mic doesn't work | In Chrome, click the icon left of the address bar → allow Microphone, then reload. Also check System Settings → Privacy & Security → Microphone → Chrome. |
| `pip install` fails | Wrong Python. Delete `backend/.venv` and redo step 3 with `python3.12`. |
| `npm install` or `npm run dev` fails | Node too old. Run `node --version`; you need 20+. `brew upgrade node`, then retry. |

## Database for deploying (MongoDB Atlas)

To deploy on Vercel you need MongoDB Atlas: interviews in progress, accounts and rate limits live there. Follow [steps_mongo.md](steps_mongo.md).
