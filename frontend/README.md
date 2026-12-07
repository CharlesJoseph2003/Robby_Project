# Frontend (Next.js)

A single-page dashboard for the Robby follow-up engine. Talks directly to
the FastAPI backend (`backend/`) over `NEXT_PUBLIC_API_URL`.

## Setup

```bash
cp .env.local.example .env.local   # NEXT_PUBLIC_API_URL=http://localhost:8000
npm install
npm run dev
```

The backend must be running (`uvicorn app.main:app --reload` from
`backend/`, with CORS already allowing `http://localhost:3000`).

## What it does

One page (`src/app/page.tsx`), three tabs, driven by a single shared
**Now** control (ISO8601 UTC; blank uses the server's real clock) plus a
refresh counter that bumps after any action, so every panel re-fetches:

1. **Load data** — `POST /ingest/run`.
2. **Quote state** tab — `GET /quotes/state`, each quote's derived state
   as of Now.
3. **Follow-ups** tab — `GET /quotes/followups`: who gets a follow-up and
   why, who's waiting on a person, and who's not eligible and why.
4. **Generate drafts** — `POST /outbox/drafts`: drafts a message (in the
   tech's voice, from the template for its reason/follow-up number) for
   each quote on the follow-up list. Each draft's id is
   `<quote_id>:after:<last_contact>`, so re-running never creates a
   duplicate.
5. **Outbox** tab — review each draft, edit its wording if needed,
   **Approve** or **Stop** it. Nothing is sent without this step.
6. **Send** (on an approved message) — re-checks eligibility against the
   live state and either sends it (writing `sent.jsonl` + a
   `message_sent` event) or blocks it with why.
7. **The loop** — a sent message's event feeds back into step 2 on the
   next run: advance Now past the cooldown window and re-check
   Follow-ups / Quote state to see the contact and the incremented
   follow-up count.

`src/lib/api.ts` holds the typed fetch calls; `src/lib/types.ts` mirrors
the backend's response shapes (kept in sync with `backend/README.md`).
