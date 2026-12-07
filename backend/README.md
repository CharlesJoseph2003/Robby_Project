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

## Outbox

`outbox` (schema in `app/db.py`) holds one row per drafted/sent follow-up
message: id, quote_id, customer_name, customer_phone, tech_name, reason,
follow_up_number, message_text, status (`draft`/`approved`/`stopped`/
`cancelled`/`sent`/`blocked`, enforced by a CHECK constraint),
status_note, created_at, updated_at.

The id is `<quote_id>:after:<last_contact_at>` (or `:after:none` if never
contacted) — built by `make_outbox_id` in `app/outbox.py` — and is the
table's primary key, so a message tied to the same quote and the same
contact moment can only ever exist once; inserting it again (via
`INSERT OR IGNORE`) just no-ops.

### Drafting

`POST /outbox/drafts?now=<ISO8601>` (`now` optional, same default):

1. **Cancels stale drafts first.** Any row still in `draft` status whose
   quote is no longer on the current `follow_ups` list gets
   `status = 'cancelled'` and `status_note` set to why — the policy's
   `not_eligible_reason` (e.g. `"closed status"`, `"contacted in the
   last 48 hours"`, `"another quote for this customer goes first"`), or
   `"customer waiting"` (or its `note`) if it moved to `needs_a_person`.
   Only rows still in `draft` are touched — once approved, stopped, or
   sent, a quote falling off the list never changes that row.
2. **Then drafts.** For each quote still on the `follow_ups` list,
   inserts a `draft` row via `make_outbox_id` + `build_message` (the
   template for its reason and follow-up number). A quote whose id
   already exists is left untouched — safe to call repeatedly, and a
   later call after a new contact happens naturally gets a new id (new
   follow-up number) rather than colliding with the earlier draft.

```json
{"now": "...", "follow_ups_considered": 21, "drafts_created": 21, "drafts_already_existed": 0, "drafts_cancelled": 0}
```

```bash
curl -X POST "http://localhost:8000/outbox/drafts?now=2026-08-16T00:00:00Z"
```

### Reviewing: approve, stop, list

Message ids contain colons (`Q-1012:after:2026-08-07T01:00:00Z`) — that's
fine unencoded in a URL path segment, no special routing needed.

- `POST /outbox/{id}/approve` — marks it `approved`. Pass a JSON body
  `{"message_text": "..."}` to use the reviewer's own wording instead of
  the template; omit the body (or the field) to keep the template text.
- `POST /outbox/{id}/stop` — marks it `stopped`. It will never be sent,
  and since the id is already taken, a later `/outbox/drafts` run can't
  recreate it.
- Both: only a message still in `draft` status can be approved or
  stopped — anything else returns `409` (unknown id returns `404`) and
  changes nothing.
- `GET /outbox` — every message; `?status=draft` (or any other valid
  status) filters. Returns `{"count": ..., "messages": [...]}`.

```bash
curl -X POST "http://localhost:8000/outbox/Q-1012:after:2026-08-07T01:00:00Z/approve" \
  -H "Content-Type: application/json" -d '{"message_text": "custom wording"}'
curl -X POST "http://localhost:8000/outbox/Q-1000:after:none/stop"
curl "http://localhost:8000/outbox?status=draft"
```

### Sending

`POST /outbox/{id}/send?now=<ISO8601>` (`now` optional, same default as
every other endpoint that takes it — used for the event timestamp, the
sent.jsonl record, and the eligibility re-check below, not a hardcoded
real-clock read) — only a message in `approved` status can be sent
(`409` otherwise, `404` for an unknown id); nothing is changed on either
error.

1. **Claims it atomically**: `UPDATE ... WHERE status = 'approved'`
   flips it to the transient `sending` status. Only the request that
   actually changes a row (`rowcount == 1`) proceeds — a second click,
   or a concurrent request, finds it no longer `approved` and errors
   out instead of sending twice.
2. **Re-checks the live state** at the moment of sending, in order:
   quote still open, customer not waiting on us, phone not messaged
   within the cooldown window, fewer than `max_follow_ups` already
   sent. The first failure marks it `blocked` with that reason (e.g.
   `"quote accepted after approval"`, `"customer replied after
   approval"`, `"phone contacted after approval"`, `"follow-up limit
   reached after approval"`) and nothing is sent.
3. **Otherwise**: appends a record to `sent.jsonl` (at the repo root,
   alongside `quotes.json`/`events.jsonl`), inserts a `message_sent`
   event directly into the `events` table (so the next engine run sees
   the contact without needing to touch the seed file), and marks it
   `sent`. The quote's `last_contact_at` field is deliberately left
   alone — the new event is what the state layer needs.

```bash
curl -X POST "http://localhost:8000/outbox/Q-1012:after:2026-08-07T01:00:00Z/send"
```

## Tests

```bash
source venv/bin/activate
pytest
```
