"""Outbox: one row per drafted/sent follow-up message.

The id ties a message to the specific contact it follows -- "<quote_id>:
after:<last_contact_at>", or "...:after:none" if the customer has never
been contacted. It's the table's primary key, so re-running the engine
against the same conversation state can never produce a second row for
it: the insert (INSERT OR IGNORE) just no-ops.

Before drafting, any row still in "draft" status whose quote has fallen
off the current follow-up list is cancelled, noting why (the policy's
not-eligible reason, or "customer waiting" for needs-a-person). Only
"draft" rows are ever touched this way -- once a person has approved,
stopped, or the message has sent, re-running this never changes it.
"""

import sqlite3
from datetime import datetime
from typing import Optional

from app.policy import evaluate_quotes
from app.state import compute_all_quote_states, to_iso
from app.templates import build_message

OUTBOX_STATUSES = {"draft", "approved", "sending", "stopped", "cancelled", "sent", "blocked"}


class OutboxMessageNotFound(Exception):
    def __init__(self, message_id: str):
        self.message_id = message_id
        super().__init__(f"no outbox message with id {message_id!r}")


class OutboxMessageNotDraft(Exception):
    def __init__(self, message_id: str, current_status: str):
        self.message_id = message_id
        self.current_status = current_status
        super().__init__(
            f"message {message_id!r} has status {current_status!r}, not 'draft'"
        )


def make_outbox_id(quote_id: str, last_contact_at: Optional[str]) -> str:
    return f"{quote_id}:after:{last_contact_at or 'none'}"


def get_outbox_row(conn: sqlite3.Connection, message_id: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM outbox WHERE id = ?", (message_id,)).fetchone()


def approve_draft(
    conn: sqlite3.Connection,
    message_id: str,
    now: datetime,
    message_text: Optional[str] = None,
) -> dict:
    """Approve a draft, optionally replacing its template text with the
    reviewer's own wording. Only a 'draft' message can be approved."""
    row = get_outbox_row(conn, message_id)
    if row is None:
        raise OutboxMessageNotFound(message_id)
    if row["status"] != "draft":
        raise OutboxMessageNotDraft(message_id, row["status"])

    final_text = message_text if message_text else row["message_text"]
    conn.execute(
        "UPDATE outbox SET status = 'approved', message_text = ?, updated_at = ? WHERE id = ?",
        (final_text, to_iso(now), message_id),
    )
    conn.commit()
    return dict(get_outbox_row(conn, message_id))


def stop_draft(conn: sqlite3.Connection, message_id: str, now: datetime) -> dict:
    """Stop a draft -- it will never be sent, and generate_drafts will
    never recreate it (same id, already taken). Only a 'draft' message
    can be stopped."""
    row = get_outbox_row(conn, message_id)
    if row is None:
        raise OutboxMessageNotFound(message_id)
    if row["status"] != "draft":
        raise OutboxMessageNotDraft(message_id, row["status"])

    conn.execute(
        "UPDATE outbox SET status = 'stopped', updated_at = ? WHERE id = ?",
        (to_iso(now), message_id),
    )
    conn.commit()
    return dict(get_outbox_row(conn, message_id))


def list_outbox(conn: sqlite3.Connection, status: Optional[str] = None) -> list[dict]:
    if status is None:
        rows = conn.execute("SELECT * FROM outbox ORDER BY quote_id, follow_up_number").fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM outbox WHERE status = ? ORDER BY quote_id, follow_up_number",
            (status,),
        ).fetchall()
    return [dict(r) for r in rows]


def _cancel_stale_drafts(conn: sqlite3.Connection, result: dict, now_iso: str) -> int:
    follow_up_quote_ids = {f["quote_id"] for f in result["follow_ups"]}

    reason_by_quote_id: dict[str, str] = {}
    for entry in result["not_eligible"]:
        reason_by_quote_id[entry["quote_id"]] = entry["not_eligible_reason"]
    for entry in result["needs_a_person"]:
        reason_by_quote_id[entry["quote_id"]] = entry.get("note") or "customer waiting"

    cur = conn.cursor()
    draft_rows = cur.execute("SELECT id, quote_id FROM outbox WHERE status = 'draft'").fetchall()

    cancelled = 0
    for row in draft_rows:
        if row["quote_id"] in follow_up_quote_ids:
            continue
        note = reason_by_quote_id.get(row["quote_id"], "no longer applies")
        cur.execute(
            """
            UPDATE outbox SET status = 'cancelled', status_note = ?, updated_at = ?
            WHERE id = ? AND status = 'draft'
            """,
            (note, now_iso, row["id"]),
        )
        cancelled += 1

    conn.commit()
    return cancelled


def generate_drafts(conn: sqlite3.Connection, now: datetime) -> dict:
    """Draft a message for every quote the policy currently ranks as a
    follow-up, as of `now`. A quote whose outbox id already exists (same
    quote, same last-contact moment) is left alone -- only a brand new
    message id gets a new draft row.

    Before drafting, cancel any still-"draft" row whose quote is no
    longer on the follow-up list."""

    result = evaluate_quotes(conn, now)
    now_iso = to_iso(now)

    cancelled = _cancel_stale_drafts(conn, result, now_iso)

    last_contact_by_quote = {
        state["quote_id"]: state.get("last_contact_at")
        for state in compute_all_quote_states(conn, now)
    }

    created = 0
    already_existed = 0

    cur = conn.cursor()
    for follow_up in result["follow_ups"]:
        quote_id = follow_up["quote_id"]
        outbox_id = make_outbox_id(quote_id, last_contact_by_quote.get(quote_id))
        message_text = build_message(
            follow_up["reason_code"],
            follow_up["follow_up_number"],
            follow_up["customer_name"],
            follow_up["tech_name"],
        )

        cur.execute(
            """
            INSERT OR IGNORE INTO outbox (
                id, quote_id, customer_name, customer_phone, tech_name, reason,
                follow_up_number, message_text, status, status_note,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'draft', NULL, ?, ?)
            """,
            (
                outbox_id,
                quote_id,
                follow_up["customer_name"],
                follow_up["customer_phone"],
                follow_up["tech_name"],
                follow_up["reason"],
                follow_up["follow_up_number"],
                message_text,
                now_iso,
                now_iso,
            ),
        )
        if cur.rowcount == 1:
            created += 1
        else:
            already_existed += 1

    conn.commit()

    return {
        "follow_ups_considered": len(result["follow_ups"]),
        "drafts_created": created,
        "drafts_already_existed": already_existed,
        "drafts_cancelled": cancelled,
    }
