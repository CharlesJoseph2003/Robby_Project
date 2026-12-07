# Frontend (Next.js)

A single-screen dashboard for the Robby follow-up engine. Talks directly
to the FastAPI backend (`backend/`) over `NEXT_PUBLIC_API_URL`.

## Setup

```bash
cp .env.local.example .env.local   # NEXT_PUBLIC_API_URL=http://localhost:8000
npm install
npm run dev
```

The backend must be running (`uvicorn app.main:app --reload` from
`backend/`, with CORS already allowing `http://localhost:3000`).

## What it does

One page (`src/app/page.tsx`), no tabs:

- **Now** — a date/time picker in Eastern time (blank = the server's real
  clock); converted to UTC (`src/lib/timezone.ts`) before it's sent
  anywhere.
- **Run** — the one button: `POST /ingest/run`, then `POST
  /outbox/drafts` (drafts a message, in the tech's voice from the
  template for its reason/follow-up number, for each quote on the
  follow-up list — a draft's id is `<quote_id>:after:<last_contact>`, so
  re-running never duplicates one), then refetches everything. Runs once
  automatically on load.
- **Drafts to review** (main column) — only `draft`-status messages,
  ranked the same way the policy ranks follow-ups (biggest amount first,
  then most recent views). Each card: customer, amount, "Follow-up N of
  3", the reason, and the message as plain text. **Edit** reveals a text
  box to change the wording; **Approve & send** does both in one step
  (re-checking eligibility live and either sending or blocking, same as
  the backend); **Stop** means it's never sent and is never recreated.
- **Needs a person** (side column) — customers waiting on an unanswered
  reply, longest-waiting first.
- **History** (side column, below) — sent, stopped and blocked messages;
  blocked ones show why.
- **Details** (collapsed) — the full not-eligible list (a closed quote
  shows "Accepted" or "Dismissed", not the raw "closed status") and the
  per-quote state table ("waiting on us" is blank for a closed quote,
  since it's moot once the quote is done).

`src/lib/api.ts` holds the typed fetch calls; `src/lib/types.ts` mirrors
the backend's response shapes; `src/lib/enrich.ts` derives the
draft-ranking, history list, and not-eligible wording from the raw API
responses (kept in sync with `backend/README.md`).
