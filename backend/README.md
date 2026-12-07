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
- The quote's `last_contact_at` field is merged into the timeline walk as
  an outbound message at its own timestamp (only if at/before `now`),
  unless a real outbound `message_sent` is already there at that exact
  instant — so it can answer a pending reply just like a real message
  would, not just sit outside the walk.
- `last_contact_at` (the computed field) — the latest outbound message in
  that merged timeline.
- `customer_waiting` — the customer's latest reply hasn't been answered
  by an outbound message yet (we're the ones being waited on).
- `follow_ups_sent` — outbound messages in the merged timeline that
  weren't answering a pending reply (one sent while a reply is unanswered
  counts as the reply, not a follow-up).
- `views_since_last_contact`, `last_view_at`, `never_opened` — from
  `quote_viewed` events.
- `phone_last_message_at` — latest message (either direction), or a
  quote's own `last_contact_at` field, across every quote sharing the
  same `customer_phone`; feeds the phone-level cooldown.

```bash
curl "http://localhost:8000/quotes/state?now=2026-08-16T00:00:00Z"
```

## Follow-up policy

`GET /quotes/followups?now=<ISO8601>` (`now` optional, same default) returns
three lists, per the Robby Follow-Up Rules PRD:

- `follow_ups` — the ranked, drafted follow-ups, with the reason.
- `needs_a_person` — quotes where the customer is waiting on an unanswered
  reply, longest-waiting first (by `waiting_since`). Entries carry a
  `note`, null except for a closed quote whose reply came after it
  closed (`"quote closed"` — see below).
- `not_eligible` — everything else, with why.

The PRD's numbers (`cooldown_hours`, `max_follow_ups`,
`big_quote_threshold`, `big_quote_quiet_days`) live in their own object,
`PolicySettings` in `app/config.py` (`policy_settings`), separate from the
general app settings.

For each quote, conditions are checked in order and the first failure wins:

1. not closed → else `closed status`, **unless** the customer's
   unanswered reply came after the quote closed, which still routes to
   `needs_a_person` marked `note: "quote closed"`. This is only knowable
   when it closed via a `quote_accepted` event (which has a timestamp,
   `closed_at`, to compare the reply against) — a reply from before it
   closed, or a close via the status field alone (no event, so no
   `closed_at`), stays `not_eligible`.
2. status known → else `unknown status`
3. created at or before `now` → else `not created yet`
4. customer isn't waiting on us → else goes to `needs_a_person` instead of
   `not_eligible`
5. nobody has messaged that phone within the cooldown window → else
   `contacted in the last 48 hours`
6. fewer than `max_follow_ups` already sent → else `3 follow ups sent`
7. there is a reason, checked in this order (first match wins): `viewed`
   (views since last contact, or since sent if never contacted),
   `never_opened` (no views ever — gets the "did it come through" message
   with the quote link), `big_quote_gone_quiet` (amount ≥
   `big_quote_threshold` and quiet for ≥ `big_quote_quiet_days`; only
   reachable by a quote that *was* viewed before, just not recently) →
   else `no reason today`
8. it's the top-ranked quote for its phone, among quotes passing 1-7 —
   biggest amount first, then most views since last contact, ties broken
   by earliest `quote_sent_at` then `quote_id` → else `another quote for
   this customer goes first`

Dates inside `reason` text (e.g. "Aug 6") are shown in America/New_York
time, converted from the stored UTC timestamps — a midnight-UTC event can
display as the previous evening's date. `amount` everywhere in the
response (not just inside `reason` text) is a whole-dollar integer.

```bash
curl "http://localhost:8000/quotes/followups?now=2026-08-16T00:00:00Z"
```

## Tests

```bash
source venv/bin/activate
pytest
```
