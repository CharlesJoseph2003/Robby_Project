"""Compute each quote's state as of a given "now".

Rules (see conversation with the user for the full spec):
- Only events at or before `now` are considered.
- Events are ordered by their own timestamp (real datetimes, not text,
  and not insertion order), since events can arrive out of order. On an
  exact tie between a reply (customer_replied, or an inbound-flagged
  message_sent) and anything else, the reply sorts last, so it can't be
  "answered" by a message at that same instant -- the customer ends up
  waiting.
- A message_sent event with no "direction" is treated as outbound.
- customer_replied is always inbound.
- closed: a quote_accepted event has happened (at/before now), or the
  quote's status is "dismissed" or "accepted" (these statuses have no
  event/timestamp of their own in this data, so they are not time-gated).
- closed_at: the quote_accepted event's timestamp, when there is one.
  None when closed came from the status field alone -- there's no event
  to say when that happened, so there's nothing to compare a reply's
  timing against.
- status_unknown: the quote's status is anything other than open,
  accepted or dismissed. The policy treats this as ineligible, same as a
  quote that hasn't been created yet as of `now`.
- quote_sent_at: earliest quote_sent event, falling back to created_at.
- last_contact_at (the field) is treated as an outbound message in the
  timeline walk itself -- merged in at its own timestamp alongside the
  real events -- rather than being bolted on after the fact, unless an
  outbound message_sent event already landed at that exact instant (then
  it's the same contact, not a second one).
- last_contact: the latest outbound message in that merged timeline,
  only counted if at/before now.
- customer_waiting: the customer's latest reply has not yet been
  answered by an outbound message -- i.e. we're the ones being waited on.
  A last_contact_at that falls after an unanswered reply counts as the
  answer, same as a real message_sent would.
- waiting_since: when customer_waiting is true, the timestamp of the
  first reply in the current unanswered streak (not the latest one, if
  the customer replied more than once before we answered) -- how long
  they've actually been waiting. None otherwise.
- follow_ups_sent: outbound messages (including last_contact_at, merged
  in as above) that were not answering a pending reply -- one sent while
  a reply is unanswered is the reply, not a follow-up.
- views_since_last_contact / last_view_at / never_opened: from
  quote_viewed events.
- phone_last_message_at: latest message (message_sent or
  customer_replied, either direction, or a quote's own last_contact_at
  field) across every quote sharing the same customer_phone -- the input
  for the phone-level cooldown.
"""

import json
import sqlite3
from datetime import datetime, timezone
from typing import Optional

QUOTE_SENT = "quote_sent"
QUOTE_VIEWED = "quote_viewed"
QUOTE_ACCEPTED = "quote_accepted"
MESSAGE_SENT = "message_sent"
CUSTOMER_REPLIED = "customer_replied"
MESSAGE_TYPES = {MESSAGE_SENT, CUSTOMER_REPLIED}
KNOWN_STATUSES = {"open", "accepted", "dismissed"}


def parse_ts(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def to_iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def resolve_now(now_str: Optional[str]) -> datetime:
    """Parse an optional ISO8601 'now' override, defaulting to the current
    time. Raises ValueError if given but unparsable -- callers that need an
    HTTP error translate that themselves."""
    if now_str is None:
        return datetime.now(timezone.utc)
    parsed = parse_ts(now_str)
    if parsed is None:
        raise ValueError(f"invalid 'now' timestamp: {now_str!r}")
    return parsed


def _is_outbound(raw_event: dict) -> bool:
    # Missing direction is treated as outbound, "just to be safe".
    return raw_event.get("direction", "outbound") != "inbound"


def _tie_break_priority(event_type: str, raw_event: dict) -> int:
    # At an exact timestamp tie, a reply sorts after everything else so
    # it can never be "answered" by a message at that same instant.
    if event_type == CUSTOMER_REPLIED:
        return 1
    if event_type == MESSAGE_SENT and not _is_outbound(raw_event):
        return 1
    return 0


def compute_quote_state(quote: dict, events: list[dict], now: datetime) -> dict:
    """events: dicts with keys type/timestamp(datetime, tz-aware)/raw, already
    filtered to timestamp <= now and sorted ascending by timestamp."""

    created_at = parse_ts(quote.get("created_at"))

    last_contact_field = parse_ts(quote.get("last_contact_at"))
    if last_contact_field is not None and last_contact_field > now:
        last_contact_field = None

    quote_sent_times = [e["timestamp"] for e in events if e["type"] == QUOTE_SENT]
    quote_sent_at = min(quote_sent_times) if quote_sent_times else created_at

    accepted_times = [e["timestamp"] for e in events if e["type"] == QUOTE_ACCEPTED]
    closed = bool(accepted_times) or quote.get("status") in ("dismissed", "accepted")
    # Only a real quote_accepted event gives us a moment it closed; a
    # status of "dismissed"/"accepted" with no such event (the status was
    # just set directly) has no timestamp to compare replies against.
    closed_at = min(accepted_times) if accepted_times else None
    status_unknown = quote.get("status") not in KNOWN_STATUSES

    # Merge last_contact_at into the timeline as an outbound message at
    # its own timestamp, unless a real outbound message_sent event is
    # already there (same contact, don't double it up).
    timeline = events
    if last_contact_field is not None and not any(
        e["type"] == MESSAGE_SENT
        and _is_outbound(e["raw"])
        and e["timestamp"] == last_contact_field
        for e in events
    ):
        synthetic_contact = {
            "type": MESSAGE_SENT,
            "timestamp": last_contact_field,
            "raw": {"direction": "outbound"},
            "tie_priority": 0,
        }
        timeline = sorted(
            events + [synthetic_contact], key=lambda e: (e["timestamp"], e["tie_priority"])
        )

    pending_reply = False
    waiting_since: Optional[datetime] = None
    follow_ups_sent = 0
    last_outbound_message_at: Optional[datetime] = None

    for e in timeline:
        if e["type"] == CUSTOMER_REPLIED:
            if not pending_reply:
                waiting_since = e["timestamp"]
            pending_reply = True
        elif e["type"] == MESSAGE_SENT:
            if not _is_outbound(e["raw"]):
                if not pending_reply:
                    waiting_since = e["timestamp"]
                pending_reply = True
                continue
            last_outbound_message_at = e["timestamp"]
            if pending_reply:
                pending_reply = False  # this message answers the open reply
                waiting_since = None
            else:
                follow_ups_sent += 1

    customer_waiting = pending_reply
    last_contact = last_outbound_message_at

    view_times = sorted(e["timestamp"] for e in events if e["type"] == QUOTE_VIEWED)
    last_view_at = view_times[-1] if view_times else None
    never_opened = not view_times
    if last_contact is not None:
        views_since_last_contact = sum(1 for t in view_times if t > last_contact)
    else:
        views_since_last_contact = len(view_times)

    return {
        "quote_id": quote["id"],
        "customer_name": quote.get("customer_name"),
        "customer_phone": quote.get("customer_phone"),
        "tech_name": quote.get("tech_name"),
        "amount": quote.get("amount"),
        "status": quote.get("status"),
        "status_unknown": status_unknown,
        "closed": closed,
        "closed_at": to_iso(closed_at),
        "created_at": to_iso(created_at),
        "quote_sent_at": to_iso(quote_sent_at),
        "last_contact_at": to_iso(last_contact),
        "customer_waiting": customer_waiting,
        "waiting_since": to_iso(waiting_since) if customer_waiting else None,
        "follow_ups_sent": follow_ups_sent,
        "views_since_last_contact": views_since_last_contact,
        "last_view_at": to_iso(last_view_at),
        "never_opened": never_opened,
    }


def compute_all_quote_states(conn: sqlite3.Connection, now: datetime) -> list[dict]:
    quotes = [dict(row) for row in conn.execute("SELECT * FROM quotes")]
    event_rows = conn.execute(
        "SELECT type, quote_id, timestamp, raw_json FROM events"
    ).fetchall()

    events_by_quote: dict[str, list[dict]] = {}
    for row in event_rows:
        ts = parse_ts(row["timestamp"])
        if ts is None or ts > now:
            continue
        raw = json.loads(row["raw_json"])
        events_by_quote.setdefault(row["quote_id"], []).append(
            {
                "type": row["type"],
                "timestamp": ts,
                "raw": raw,
                "tie_priority": _tie_break_priority(row["type"], raw),
            }
        )
    for evs in events_by_quote.values():
        evs.sort(key=lambda e: (e["timestamp"], e["tie_priority"]))

    phone_message_times: dict[str, list[datetime]] = {}
    for quote in quotes:
        phone = quote.get("customer_phone")
        if not phone:
            continue
        last_contact_field = parse_ts(quote.get("last_contact_at"))
        if last_contact_field is not None and last_contact_field <= now:
            phone_message_times.setdefault(phone, []).append(last_contact_field)
        for e in events_by_quote.get(quote["id"], []):
            if e["type"] in MESSAGE_TYPES:
                phone_message_times.setdefault(phone, []).append(e["timestamp"])
    phone_last_message = {
        phone: max(times) for phone, times in phone_message_times.items() if times
    }

    results = []
    for quote in quotes:
        state = compute_quote_state(quote, events_by_quote.get(quote["id"], []), now)
        phone = quote.get("customer_phone")
        state["phone_last_message_at"] = to_iso(
            phone_last_message.get(phone) if phone else None
        )
        results.append(state)
    return results
