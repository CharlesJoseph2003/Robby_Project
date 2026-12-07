# Robby

A follow-up engine for quotes: it decides which customers are worth a
nudge today, drafts the message, and lets a person review and send it.
Backend is FastAPI + SQLite (`backend/`), frontend is Next.js (`frontend/`).

## Running it

You need two terminals — the backend and the frontend run at the same time.

**Backend** (http://localhost:8000, docs at `/docs`):

```bash
cd backend
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

**Frontend** (http://localhost:3000):

```bash
cd frontend
cp .env.local.example .env.local
npm install
npm run dev
```

Open http://localhost:3000. The page runs the engine automatically on
load (ingests `quotes.json`/`events.jsonl` from the repo root, drafts
follow-ups, and shows them for review).

Full endpoint-by-endpoint detail — ingest, quote state, the policy
engine, the outbox lifecycle — is in [backend/README.md](backend/README.md).
What the UI shows and how it's organized is in
[frontend/README.md](frontend/README.md).

### Tests

```bash
cd backend
source venv/bin/activate
pytest
```

## Follow-up policy and why

A quote gets a follow-up only if:

- **It's still open.** We never text accepted or dismissed quotes.
- **The customer isn't waiting on us.** If they replied and we haven't
  answered, the quote goes to "Needs a person" instead. A templated
  nudge is the wrong response to a real question.
- **Nobody has texted that phone in the last 48 hours.** The cooldown is
  per phone, not per quote, because one customer with two quotes is
  still one person.
- **We've sent fewer than 3 follow-ups.** After three unanswered texts,
  more are likely to hurt the shop's reputation rather than win the job.

There also has to be a reason to reach out today (first match wins):

1. **They viewed it since we last reached out.** That's the strongest
   sign they're still deciding.
2. **They never opened it.** It may have been missed, so the message
   resends the link.
3. **It's over $5,000 and has gone quiet for 3+ days.**

Who goes first:

- Bigger quotes first, then the ones with more views.
- One follow-up per phone per run. If a customer has several quotes, the
  biggest one goes first.

When unsure, don't send:

- An unknown status, or a reply and a message with the same timestamp,
  leads to no text.
- A missed follow-up costs little. A wrong text to someone who just
  accepted, or who's waiting on an answer, costs trust.

(See [backend/README.md#follow-up-policy](backend/README.md) for the
exact, implemented rule order, including edge cases like a reply arriving
after a quote closes.)
