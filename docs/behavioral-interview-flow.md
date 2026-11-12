# How a behavioral interview runs

This document follows one **Behavioral mode** interview from start to finish: what happens first, how each answer is handled, and how Alex picks what to ask next. Resume mode uses the same machinery with resume items instead of competencies (see the end).

Default timings are shown below. All of them can be changed in `backend/.env` (see [Settings](#settings)).

---

## 1. Before the interview: the Start screen

The candidate picks:
- **Company:** a search box. Typing shows up to 8 matches; "General" means no specific company.
- **Role:** for example Backend or AI Engineer. The screen shows the company's real job title, such as "Software Development Engineer" at Amazon.
- **Level:** Fresher, SDE-1, SDE-2 or Senior.

If they made a profile, it's sent too: student or working, role, skills and so on. The CGPA is never sent to any model.

### The question pack ("reference block")
On **Start**, the backend (`question_bank.py::block`) builds the **reference block** for that exact company + role + level:

1. It looks up `data/reference.json`, which holds behavioral questions only (built from the big source file), grouped by **competency**: teamwork, conflict, ownership and so on.
2. It keeps only the questions tagged for the chosen level.
3. **Top-up:** if the block is thin (fewer than 3 competencies or fewer than 15 questions), it fills gaps from our own `data/behavioral_bank.json`. Every Fresher block gets this top-up.
4. Every prompt uses the real job title, never the internal role key.

The block goes into **both** Alex's prompt and the evaluator's prompt, as reference context. Alex rephrases the questions in her own words and never reads them out.

---

## 2. The three AI roles

| Role | Speaks to the candidate? | Job |
|---|---|---|
| **Alex** (interviewer, `interviewer.py`) | Yes | Phrases every turn: one short reaction plus exactly one question. She never decides the flow. |
| **Evaluator** (`evaluator.py`) | No | Silently grades every answer on 4 pillars, 1–5 each (trustworthiness, clarity, correctness, depth), and sets a few flags (below). |
| **Reporter** (`report.py`) | No (at the end) | Writes the feedback, with no numbers. |

**Who decides what happens next?** None of the models. A plain function, `policy.py::next_step()`, decides, so the flow is predictable and testable.

---

## 3. Minute 0: the greeting

`InterviewSession.start()` starts the clock and asks Alex for the greeting:

> "Hi Priya, I'm Alex. I'll be conducting your SDE-2 AI Engineer behavioral interview today. It'll take about 30 minutes. To start, tell me a bit about yourself."

She gives only her name: no title, no company, and the role is said once. The first question is always **"Tell me about yourself"** (the intro).

---

## 4. Every answer goes through the same five steps

```
candidate answers
   │
   ▼
① Evaluator grades it ──► 4 pillar grades + gaps + flags
   │
   ▼
② Policy picks the next action (pure function, fixed order, section 5)
   │
   ▼
③ Session plans it (which topic, which follow-up angle, ...)
   │
   ▼
④ Alex phrases it (one reaction + one question)
   │
   ▼
⑤ Commit: save the graded answer, the transcript and the new current question
```

- **Atomic:** if any model call fails, nothing is saved and the same answer can simply be sent again.
- **Empty answer:** Alex says "Take your time, whenever you're ready." Nothing is graded and nothing changes.

### What the evaluator returns
| Field | Used for |
|---|---|
| `trustworthiness`, `clarity`, `correctness`, `depth` (1–5) | weak-answer follow-ups, and the final feedback |
| `gaps`, `weakest_pillar`, `follow_up_angle` | what a follow-up should probe |
| `derived_question` | a natural follow-on thread, if the answer opened one |
| `off_topic` | the answer didn't address the question (counts as weak) |
| `conduct` (`ok` / `off_topic` / `disrespectful`) | warnings, never a grade |
| `wants_to_end` | the candidate asked to end the interview |
| `cannot_answer` | "I don't know" / "that never happened to me" |

If the evaluator fails, the answer gets placeholder grades marked **degraded**. A degraded answer never triggers follow-ups, warnings or skips, and never counts in the feedback.

---

## 5. How the next step is chosen (the decision order)

After each graded answer, `next_step()` checks these **in order** and the **first match wins**:

| # | Check | What happens |
|---|---|---|
| 1 | Time is up, or "any questions?" was already asked | **Close.** Alex wraps up, then the feedback opens. |
| 2 | The candidate asked to end ("I want to end the interview") | **End now:** a fixed line, "Of course, let's end the interview here…", with no model call. |
| 3 | A disrespectful or deliberately off-topic reply | **Warning** on the 1st and 2nd offence (the 2nd is the "final warning"); the same question is asked again. On the **3rd** offence the interview **ends**. |
| 4 | The last question was already asked | Ask **"Do you have any questions for me?"** |
| 5 | We're in the **final window** (the last 8 minutes) | Ask the **last question**. |
| 6 | The candidate **can't answer** | First time: ask **one easier version** of the same question. Still can't (or it was a follow-up): **"No problem, let's move on"** and the next main question. |
| 7 | A main question that hasn't had its probe yet | **Follow-up**: every main question gets at least 1 probe, even after a strong answer. |
| 8 | A **weak answer** (pillar average below 3.5, or off-topic) | **Follow-up** on the weakest pillar, up to 2 per question. |
| 9 | The answer opened a natural thread (`derived_question`) | **Derived question**, at most 2 in a row. |
| 10 | Otherwise | **Next main question.** |

### How the "next main question" is picked
- The session keeps a list of **competencies already used**.
- It picks a **random competency not used yet** from the block (`_next_topic`). Once all are used, it starts again, never repeating the one just asked.
- Alex receives an instruction such as *"ask ONE behavioral question about a real past situation that shows **teamwork**, drawing on the reference questions for it"*, and phrases it herself.
- If the block somehow has no competencies at all, Alex picks a competency that hasn't been covered yet (`NO_BANK_LEFT`).

### How follow-ups work
- Each main question starts a **thread**. Its follow-ups belong to the same thread and are counted on it (`follow_ups_used`).
- A follow-up probes the **weakest pillar** with the evaluator's angle. If the evaluator gave no angle, a default is used, for example *"Ask for a specific example of something they personally did"* for trustworthiness.
- Alex never says an answer was weak, and never changes the topic during a follow-up.
- **Caps:** at most 2 follow-ups per question (`MAX_FOLLOW_UPS`). After that, the interview moves on even if the answer is still weak.

### How derived questions work
- When an answer mentions something a real interviewer would dig into (a project, a conflict, a claim), the evaluator suggests a **derived question**.
- It starts a **new thread under the current one**; the path map shows it indented.
- At most **2 derived questions in a row** (`MAX_DERIVED_CHAIN`); then the interview goes back to a fresh competency.

---

## 6. The end of the interview

```
… main questions & follow-ups …
        │  (final window starts at minute 22 of 30)
        ▼
  LAST QUESTION  ── "We're almost out of time, so one last question…"
        │
        ▼
  "Do you have any questions for me?"
        │  (this reply is NOT graded)
        ▼
  CLOSE ── Alex answers briefly and honestly (no invented company facts),
           thanks them and says the interview is complete
        │
        ▼
  FEEDBACK page + interview path map
```

- **The last question:** if the previous answer was strong and opened a natural thread, the last question follows that thread. Otherwise it's a fresh competency from the reference questions.
- **Ways to end early** (feedback still covers the answers given so far):
  - the **End** chip in the top bar (after "End the interview?" → End);
  - **saying** "I want to end the interview";
  - **3 conduct offences** (the feedback adds a line saying it was ended early).

  The **X** button means leave without feedback.

---

## 7. The feedback and the path map

**Feedback (`report.py`), with no numbers anywhere:**
- For each pillar: **"Needs work"** or **"Went well"**, plus a reason pointing to a specific answer.
- A pillar "lacked" is decided by the **facts, not the model**: the pillar's average across answers is below 3.5, **or** any single answer scored 2 or less.
- **Skills to improve:** behavioral skills only.
- If the reporter writes any digit or score, it's asked to rewrite once, and anything still breaking the rule is stripped.
- Warned replies, the end request and the reply to "any questions?" are not graded.

**Path map ("Your interview path"):**
- It shows You → About you → each thread, with derived threads indented under the thread they came from, and follow-ups merged into their thread.
- The shape comes from the session; one model call only names each node in 2–4 words. It has no scores and no judgement.

---

## 8. A worked example (30-minute interview)

| Time | Alex | Candidate | Evaluator / policy | Next action |
|---|---|---|---|---|
| 0:00 | Greeting + "Tell me about yourself" | Talks about an internship | strong, suggests "Tell me more about the internship" | **Derived** |
| 2:30 | Asks about the internship | Vague "we did…" | weak on trustworthiness | **Follow-up** ("what was *your* part?") |
| 4:00 | Probe | Clear personal role | ok | **Next main**: random unused competency, e.g. *conflict* |
| 5:00 | Conflict question | "I don't know, that never happened" | `cannot_answer` | **Easier version** ("any disagreement, even in a college project?") |
| 6:00 | Easier version | Gives a small example | ok, main thread, no probe yet | **Follow-up** (the mandatory probe) |
| 7:30 | Probe | Good answer | strong | **Next main**, e.g. *ownership* |
| … | … | … | … | … |
| 22:00 | | (answer ends inside the final window) | | **Last question** |
| 25:00 | Last question | Answers | | **"Any questions for me?"** |
| 26:00 | | Asks about the team | not graded | **Close** → feedback |

---

## 9. Voice vs text

- **Voice:** Alex's lines are spoken with one fixed Deepgram voice. The mic opens **only after her audio ends**, and an answer is sent after 2.5 s of silence. Captions are revealed word by word, timed to the audio.
- **Text:** the candidate types; the flow is exactly the same.
- **Behavioral mode never asks technical questions.** If a candidate goes deep into technical detail, Alex steers back to their role, decisions, teamwork and the outcome.

---

## Settings

All in `backend/.env` (read by `backend/app/config.py`):

| Setting | Default | Meaning |
|---|---|---|
| `INTERVIEW_MINUTES` | 30 | total length |
| `FINAL_WINDOW_MINUTES` | 8 | the last question is asked once this much time is left |
| `PASS_THRESHOLD` | 3.5 | pillar average below this = weak answer |
| `MIN_FOLLOW_UPS` | 1 | probes every main question gets |
| `MAX_FOLLOW_UPS` | 2 | most follow-ups per question |
| `MAX_DERIVED_CHAIN` | 2 | most derived questions in a row |
| `MAX_CONDUCT_STRIKES` | 3 | the offence that ends the interview |

---

## Resume mode in one paragraph

Resume mode follows the same steps and decision order. The differences:
- The "competencies" are the **resume items the candidate kept**, asked **in resume order** (not at random).
- Each item opens with a technical or behavioral angle, depending on the chosen mix. Leadership items always open behaviorally.
- Questions are anchored in what the resume actually says, and contact details are removed before any model sees it.

## Where to look in the code

| What | File |
|---|---|
| Decision order | `backend/app/interview/policy.py` (`next_step`) |
| The interview itself (start / answer / end / report) | `backend/app/interview/session.py` |
| Alex's prompts and per-turn instructions | `backend/app/interview/interviewer.py` |
| Grading prompt and flags | `backend/app/interview/evaluator.py`, `models.py` |
| Question pack | `backend/app/question_bank.py`, `data/reference.json`, `data/behavioral_bank.json` |
| Feedback and path map | `backend/app/interview/report.py`, `journey.py` |
