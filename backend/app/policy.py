"""Follow-up policy: which quotes get a drafted follow-up, why, and why not.

See the Robby Follow-Up Rules PRD. For each quote, conditions are checked
in order and the first failure wins:

1. not closed -- unless the customer's unanswered reply came after the
   quote closed (only knowable when it closed via a quote_accepted
   event, which has a timestamp), in which case it still goes to
   "needs a person", marked "quote closed". A reply from before it
   closed, or a close with no event to time it by, stays not eligible.
2. status known (not status_unknown)
3. created at or before `now`
4. the customer isn't waiting on us (no unanswered reply) -- if this one
   fails, the quote goes to "needs a person" instead of "not eligible"
5. nobody has messaged that phone, in either direction, within the
   cooldown window (or never) -- phone_last_message_at from the state
   layer, which already folds in every quote sharing that phone
6. fewer than max_follow_ups already sent
7. there is a reason (checked in this order, first match wins):
     - viewed: views since last contact (or since sent, if never
       contacted)
     - never opened: no views at all, ever
     - big quote gone quiet: amount >= big_quote_threshold and it's been
       quiet (no contact) for >= big_quote_quiet_days
8. it's the top-ranked quote for its phone, among quotes that passed
   1-7 -- biggest amount first, then most views since last contact
   (ties broken deterministically by earliest quote_sent_at, then
   quote_id, so the result is stable)

A quote failing 2, 3, or 5-7 is not eligible, with that condition's
name. A quote failing 4, or 1 in the closed-but-reply-came-after way
described above, goes to "needs a person" instead, ranked
longest-waiting first across both cases. A quote that passes 1-7 but
loses the phone-level ranking is not eligible with "another quote for
this customer goes first".
"""

import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from app.config import policy_settings
from app.state import compute_all_quote_states, parse_ts

REASON_VIEWED = "viewed"
REASON_BIG_QUOTE_QUIET = "big_quote_gone_quiet"
REASON_NEVER_OPENED = "never_opened"

_MAX_SORT_DATETIME = datetime.max.replace(tzinfo=timezone.utc)
_DISPLAY_TZ = ZoneInfo("America/New_York")


def _fmt_date(dt: datetime) -> str:
    local = dt.astimezone(_DISPLAY_TZ)
    return f"{local.strftime('%b')} {local.day}"


def _fmt_amount(amount) -> str:
    return f"${round(amount or 0):,}"


def _pluralize(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def determine_reason(state: dict, now: datetime) -> Optional[str]:
    if (state.get("views_since_last_contact") or 0) > 0:
        return REASON_VIEWED

    if state.get("never_opened"):
        return REASON_NEVER_OPENED

    amount = state.get("amount") or 0
    if amount >= policy_settings.big_quote_threshold:
        reference = parse_ts(state.get("last_contact_at")) or parse_ts(state.get("quote_sent_at"))
        if reference is not None and (now - reference) >= timedelta(
            days=policy_settings.big_quote_quiet_days
        ):
            return REASON_BIG_QUOTE_QUIET

    return None


def build_reason_text(reason_code: str, state: dict, now: datetime) -> str:
    last_contact = parse_ts(state.get("last_contact_at"))
    quote_sent_at = parse_ts(state.get("quote_sent_at"))

    if reason_code == REASON_VIEWED:
        times = _pluralize(state.get("views_since_last_contact") or 0, "time")
        if last_contact is not None:
            return f"Viewed {times} since we last reached out on {_fmt_date(last_contact)}"
        return f"Viewed {times} since it was sent on {_fmt_date(quote_sent_at)}"

    if reason_code == REASON_BIG_QUOTE_QUIET:
        reference = last_contact or quote_sent_at
        days = (now - reference).days
        return f"{_fmt_amount(state.get('amount'))} quote, no contact in {_pluralize(days, 'day')}"

    if reason_code == REASON_NEVER_OPENED:
        return f"Never opened since it was sent on {_fmt_date(quote_sent_at)}"

    return ""


def _rank_key(state: dict):
    quote_sent_at = parse_ts(state.get("quote_sent_at")) or _MAX_SORT_DATETIME
    return (
        -(state.get("amount") or 0),
        -(state.get("views_since_last_contact") or 0),
        quote_sent_at,
        state["quote_id"],
    )


def _summary_entry(state: dict) -> dict:
    return {
        "quote_id": state["quote_id"],
        "customer_name": state.get("customer_name"),
        "customer_phone": state.get("customer_phone"),
        "tech_name": state.get("tech_name"),
        "amount": round(state.get("amount") or 0),
    }


def _not_eligible_entry(state: dict, reason: str) -> dict:
    return {**_summary_entry(state), "not_eligible_reason": reason}


def _needs_a_person_entry(state: dict, note: Optional[str] = None) -> dict:
    return {
        **_summary_entry(state),
        "waiting_since": state.get("waiting_since"),
        "note": note,
    }


def _follow_up_entry(state: dict, reason_code: str, now: datetime) -> dict:
    return {
        **_summary_entry(state),
        "reason_code": reason_code,
        "reason": build_reason_text(reason_code, state, now),
        "follow_up_number": (state.get("follow_ups_sent") or 0) + 1,
    }


def evaluate_quotes(conn: sqlite3.Connection, now: datetime) -> dict:
    states = compute_all_quote_states(conn, now)
    cooldown = timedelta(hours=policy_settings.cooldown_hours)

    passed: list[tuple[dict, str]] = []
    needs_a_person: list[dict] = []
    not_eligible: list[dict] = []

    for state in states:
        if state["closed"]:
            closed_at = parse_ts(state.get("closed_at"))
            waiting_since = (
                parse_ts(state.get("waiting_since")) if state["customer_waiting"] else None
            )
            if waiting_since is not None and closed_at is not None and waiting_since > closed_at:
                needs_a_person.append(_needs_a_person_entry(state, note="quote closed"))
            else:
                not_eligible.append(_not_eligible_entry(state, "closed status"))
            continue
        if state["status_unknown"]:
            not_eligible.append(_not_eligible_entry(state, "unknown status"))
            continue
        created_at = parse_ts(state.get("created_at"))
        if created_at is not None and created_at > now:
            not_eligible.append(_not_eligible_entry(state, "not created yet"))
            continue
        if state["customer_waiting"]:
            needs_a_person.append(_needs_a_person_entry(state))
            continue
        phone_last_message = parse_ts(state.get("phone_last_message_at"))
        if phone_last_message is not None and (now - phone_last_message) < cooldown:
            not_eligible.append(_not_eligible_entry(state, "contacted in the last 48 hours"))
            continue
        if (state["follow_ups_sent"] or 0) >= policy_settings.max_follow_ups:
            not_eligible.append(_not_eligible_entry(state, "3 follow ups sent"))
            continue
        reason_code = determine_reason(state, now)
        if reason_code is None:
            not_eligible.append(_not_eligible_entry(state, "no reason today"))
            continue
        passed.append((state, reason_code))

    by_phone: dict[str, list[tuple[dict, str]]] = defaultdict(list)
    for state, reason_code in passed:
        key = state.get("customer_phone") or f"__no_phone_{state['quote_id']}"
        by_phone[key].append((state, reason_code))

    top_picks: list[tuple[dict, str]] = []
    for group in by_phone.values():
        group.sort(key=lambda pair: _rank_key(pair[0]))
        top_picks.append(group[0])
        for state, _ in group[1:]:
            not_eligible.append(
                _not_eligible_entry(state, "another quote for this customer goes first")
            )

    top_picks.sort(key=lambda pair: _rank_key(pair[0]))
    follow_ups = [_follow_up_entry(state, reason_code, now) for state, reason_code in top_picks]

    needs_a_person.sort(key=lambda entry: parse_ts(entry["waiting_since"]) or _MAX_SORT_DATETIME)

    return {
        "follow_ups": follow_ups,
        "needs_a_person": needs_a_person,
        "not_eligible": not_eligible,
    }
