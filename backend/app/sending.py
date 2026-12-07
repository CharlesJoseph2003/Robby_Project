"""Send an approved outbox message.

1. Must be "approved" -- anything else is an error, nothing changes.
2. Claimed atomically: an UPDATE ... WHERE status = 'approved' flips it
   to "sending". Only the request that actually lands that update (one
   row changed) proceeds; a second click, or a concurrent request, finds
   the row no longer "approved" and errors out instead of sending again.
3. Re-checked against the live state at the moment of sending -- in this
   order: quote still open, customer not waiting on us, phone not
   messaged in the cooldown window, fewer than max_follow_ups already
   sent. The first that fails blocks the message with that reason;
   nothing is sent.
4. Otherwise: append a record to sent.jsonl, insert a message_sent event
   (so the next engine run sees the contact), and mark it "sent". The
   quote's last_contact_at field is intentionally left alone -- the new
   event is what the state layer needs.
"""

import json
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from app.config import policy_settings, settings
from app.outbox import OutboxMessageNotFound, get_outbox_row
from app.state import compute_all_quote_states, parse_ts, to_iso


class OutboxMessageNotApproved(Exception):
    def __init__(self, message_id: str, current_status: str):
        self.message_id = message_id
        self.current_status = current_status
        super().__init__(
            f"message {message_id!r} has status {current_status!r}, not 'approved'"
        )


def _quote_state(conn: sqlite3.Connection, quote_id: str, now: datetime) -> Optional[dict]:
    for state in compute_all_quote_states(conn, now):
        if state["quote_id"] == quote_id:
            return state
    return None


def _blocked_reason(state: dict, now: datetime) -> Optional[str]:
    if state["closed"]:
        # The status field may still say "open" if it closed via a
        # quote_accepted event rather than the status field itself --
        # that event is the only other way to close, so call it accepted.
        status_word = state["status"] if state["status"] in ("accepted", "dismissed") else "accepted"
        return f"quote {status_word} after approval"

    if state["customer_waiting"]:
        return "customer replied after approval"

    phone_last_message = parse_ts(state.get("phone_last_message_at"))
    if phone_last_message is not None and (now - phone_last_message) < timedelta(
        hours=policy_settings.cooldown_hours
    ):
        return "phone contacted after approval"

    if (state.get("follow_ups_sent") or 0) >= policy_settings.max_follow_ups:
        return "follow-up limit reached after approval"

    return None


def _append_sent_log(row: sqlite3.Row, now_iso: str, event_id: str, path: Optional[Path] = None) -> None:
    out_path = Path(path) if path else settings.sent_file
    out_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "event_id": event_id,
        "outbox_id": row["id"],
        "quote_id": row["quote_id"],
        "customer_name": row["customer_name"],
        "customer_phone": row["customer_phone"],
        "tech_name": row["tech_name"],
        "reason": row["reason"],
        "follow_up_number": row["follow_up_number"],
        "message_text": row["message_text"],
        "sent_at": now_iso,
    }
    with out_path.open("a") as f:
        f.write(json.dumps(record, sort_keys=True) + "\n")


def send_message(
    conn: sqlite3.Connection,
    message_id: str,
    now: datetime,
    sent_log_path: Optional[Path] = None,
) -> dict:
    row = get_outbox_row(conn, message_id)
    if row is None:
        raise OutboxMessageNotFound(message_id)
    if row["status"] != "approved":
        raise OutboxMessageNotApproved(message_id, row["status"])

    now_iso = to_iso(now)
    cur = conn.cursor()

    # Atomic claim: only the caller that actually flips this row wins it.
    cur.execute(
        "UPDATE outbox SET status = 'sending', updated_at = ? WHERE id = ? AND status = 'approved'",
        (now_iso, message_id),
    )
    conn.commit()
    if cur.rowcount == 0:
        current = get_outbox_row(conn, message_id)
        raise OutboxMessageNotApproved(message_id, current["status"] if current else "unknown")

    claimed = get_outbox_row(conn, message_id)
    quote_state = _quote_state(conn, claimed["quote_id"], now)
    reason = _blocked_reason(quote_state, now) if quote_state is not None else "quote not found"

    if reason is not None:
        cur.execute(
            "UPDATE outbox SET status = 'blocked', status_note = ?, updated_at = ? WHERE id = ?",
            (reason, now_iso, message_id),
        )
        conn.commit()
        return dict(get_outbox_row(conn, message_id))

    event_id = str(uuid.uuid4())
    event = {
        "event_id": event_id,
        "type": "message_sent",
        "quote_id": claimed["quote_id"],
        "timestamp": now_iso,
        "channel": "sms",
        "direction": "outbound",
    }
    cur.execute(
        """
        INSERT OR IGNORE INTO events (event_id, type, quote_id, timestamp, raw_json, ingested_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            event_id,
            "message_sent",
            claimed["quote_id"],
            now_iso,
            json.dumps(event, sort_keys=True),
            now_iso,
        ),
    )

    _append_sent_log(claimed, now_iso, event_id, sent_log_path)

    cur.execute(
        "UPDATE outbox SET status = 'sent', updated_at = ? WHERE id = ?",
        (now_iso, message_id),
    )
    conn.commit()
    return dict(get_outbox_row(conn, message_id))
