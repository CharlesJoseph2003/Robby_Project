# Backend (FastAPI)

## Setup

```bash
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
source venv/bin/activate
uvicorn app.main:app --reload
```

API available at http://localhost:8000, docs at http://localhost:8000/docs.

## Ingest

Loads `quotes.json` and `events.jsonl` (expected at the repo root, one level
up from `backend/`) into a SQLite db at `backend/data/app.db`. Quotes are
keyed by `id`, events by `event_id`, so running it again never adds
duplicates — each row is INSERT OR IGNORE against its key. Broken JSON
lines or records missing a required field are skipped and counted, not
raised. Event rows keep the original record (including unknown types and
quote ids not present in quotes.json) in `raw_json`; nothing is reordered
at this step.

CLI:

```bash
source venv/bin/activate
python scripts/ingest.py
```

API:

```bash
curl -X POST http://localhost:8000/ingest/run
```

Both return the same JSON summary (records seen / inserted / duplicates
skipped / invalid skipped, for quotes and events separately).

## Quote state

`GET /quotes/state?now=<ISO8601>` (`now` optional, defaults to the current
time) returns the derived state of every quote as of that moment: events
after `now` are ignored, and each quote's events are ordered by their own
timestamp (not insertion order) before being walked. On an exact tie
between a reply (`customer_replied`, or an inbound-flagged `message_sent`)
and anything else, the reply sorts last, so it's never "answered" by a
message at that same instant. Per quote:

- `status_unknown` — the quote's status is anything other than `open`,
  `accepted` or `dismissed`. The policy layer treats this, and a quote
  not yet created as of `now`, as ineligible for follow-up.
- `closed` — a `quote_accepted` event has happened by `now`, or status is
  `dismissed` or `accepted` (these statuses aren't tied to an
  event/timestamp in this data, so they aren't time-gated).
- `quote_sent_at` — earliest `quote_sent` event, else `created_at`.
- `last_contact_at` — the later of the latest outbound `message_sent` and
  the quote's `last_contact_at` field, each only if at/before `now`.
- `customer_waiting` — the customer's latest reply hasn't been answered
  by an outbound message yet (we're the ones being waited on).
- `follow_ups_sent` — outbound messages that weren't answering a pending
  reply (one sent while a reply is unanswered counts as the reply, not a
  follow-up); the `last_contact_at` field counts as one extra follow-up
  unless it exactly matches an outbound message's timestamp.
- `views_since_last_contact`, `last_view_at`, `never_opened` — from
  `quote_viewed` events.
- `phone_last_message_at` — latest message (either direction), or a
  quote's own `last_contact_at` field, across every quote sharing the
  same `customer_phone`; feeds the phone-level cooldown.

```bash
curl "http://localhost:8000/quotes/state?now=2026-08-16T00:00:00Z"
```

## Tests

```bash
source venv/bin/activate
pytest
```
