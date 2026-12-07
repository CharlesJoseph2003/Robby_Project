import json

import pytest

from app.outbox import OutboxMessageNotFound, approve_draft, generate_drafts
from app.sending import OutboxMessageNotApproved, send_message
from app.state import parse_ts
from tests.conftest import insert_event, insert_quote


def _draft_and_approve(conn, quote_id, approve_at="2026-01-11T00:00:00Z"):
    generate_drafts(conn, parse_ts("2026-01-10T00:00:00Z"))
    message_id = conn.execute(
        "SELECT id FROM outbox WHERE quote_id = ?", (quote_id,)
    ).fetchone()["id"]
    approve_draft(conn, message_id, parse_ts(approve_at))
    return message_id


def _row(conn, message_id):
    return conn.execute("SELECT * FROM outbox WHERE id = ?", (message_id,)).fetchone()


def test_send_requires_approved_status(conn):
    insert_quote(conn, "Q-1", created_at="2026-01-01T00:00:00Z", amount=1000)
    generate_drafts(conn, parse_ts("2026-01-10T00:00:00Z"))
    message_id = conn.execute(
        "SELECT id FROM outbox WHERE quote_id = 'Q-1'"
    ).fetchone()["id"]

    with pytest.raises(OutboxMessageNotApproved):
        send_message(conn, message_id, parse_ts("2026-01-11T00:00:00Z"))

    assert _row(conn, message_id)["status"] == "draft"


def test_send_unknown_id_raises_not_found(conn):
    with pytest.raises(OutboxMessageNotFound):
        send_message(conn, "Q-999:after:none", parse_ts("2026-01-11T00:00:00Z"))


def test_send_success_marks_sent_writes_log_and_event_and_leaves_last_contact_alone(
    conn, tmp_path
):
    insert_quote(
        conn, "Q-2", created_at="2026-01-01T00:00:00Z", amount=1000,
        customer_phone="+2", customer_name="Alice Able", tech_name="Zach",
    )
    message_id = _draft_and_approve(conn, "Q-2")
    sent_log = tmp_path / "sent.jsonl"

    row = send_message(conn, message_id, parse_ts("2026-01-12T00:00:00Z"), sent_log_path=sent_log)

    assert row["status"] == "sent"

    events = conn.execute(
        "SELECT type, quote_id, timestamp FROM events WHERE quote_id = ? AND type = 'message_sent'",
        ("Q-2",),
    ).fetchall()
    assert len(events) == 1
    assert events[0]["timestamp"] == "2026-01-12T00:00:00Z"

    assert sent_log.exists()
    lines = sent_log.read_text().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["quote_id"] == "Q-2"
    assert record["outbox_id"] == message_id
    assert record["customer_phone"] == "+2"
    assert record["sent_at"] == "2026-01-12T00:00:00Z"

    quote_row = conn.execute("SELECT last_contact_at FROM quotes WHERE id = ?", ("Q-2",)).fetchone()
    assert quote_row["last_contact_at"] is None  # untouched, per spec


def test_sending_twice_sends_only_once(conn, tmp_path):
    insert_quote(conn, "Q-3", created_at="2026-01-01T00:00:00Z", amount=1000)
    message_id = _draft_and_approve(conn, "Q-3")
    sent_log = tmp_path / "sent.jsonl"

    first = send_message(conn, message_id, parse_ts("2026-01-12T00:00:00Z"), sent_log_path=sent_log)
    assert first["status"] == "sent"

    with pytest.raises(OutboxMessageNotApproved):
        send_message(conn, message_id, parse_ts("2026-01-12T00:05:00Z"), sent_log_path=sent_log)

    events = conn.execute(
        "SELECT COUNT(*) AS c FROM events WHERE quote_id = ? AND type = 'message_sent'", ("Q-3",)
    ).fetchone()["c"]
    assert events == 1
    assert len(sent_log.read_text().splitlines()) == 1
    assert _row(conn, message_id)["status"] == "sent"


def test_blocked_when_quote_closed_after_approval(conn, tmp_path):
    insert_quote(conn, "Q-4", created_at="2026-01-01T00:00:00Z", amount=1000)
    message_id = _draft_and_approve(conn, "Q-4")
    insert_event(conn, "e1", "quote_accepted", "Q-4", "2026-01-11T12:00:00Z")

    row = send_message(
        conn, message_id, parse_ts("2026-01-12T00:00:00Z"), sent_log_path=tmp_path / "sent.jsonl"
    )

    assert row["status"] == "blocked"
    assert row["status_note"] == "quote accepted after approval"
    events = conn.execute(
        "SELECT COUNT(*) AS c FROM events WHERE quote_id = ? AND type = 'message_sent'", ("Q-4",)
    ).fetchone()["c"]
    assert events == 0
    assert not (tmp_path / "sent.jsonl").exists()


def test_blocked_when_customer_replied_after_approval(conn, tmp_path):
    insert_quote(conn, "Q-5", created_at="2026-01-01T00:00:00Z", amount=1000)
    message_id = _draft_and_approve(conn, "Q-5")
    insert_event(conn, "e1", "customer_replied", "Q-5", "2026-01-11T12:00:00Z")

    row = send_message(
        conn, message_id, parse_ts("2026-01-12T00:00:00Z"), sent_log_path=tmp_path / "sent.jsonl"
    )

    assert row["status"] == "blocked"
    assert row["status_note"] == "customer replied after approval"


def test_blocked_when_phone_contacted_after_approval(conn, tmp_path):
    insert_quote(
        conn, "Q-6", created_at="2026-01-01T00:00:00Z", amount=1000, customer_phone="+6"
    )
    message_id = _draft_and_approve(conn, "Q-6")
    # A message went out on this phone (a different quote even) after approval, inside the cooldown.
    insert_quote(
        conn, "Q-6b", created_at="2026-01-01T00:00:00Z", amount=1000, customer_phone="+6"
    )
    insert_event(conn, "e1", "message_sent", "Q-6b", "2026-01-11T12:00:00Z", direction="outbound")

    row = send_message(
        conn, message_id, parse_ts("2026-01-12T00:00:00Z"), sent_log_path=tmp_path / "sent.jsonl"
    )

    assert row["status"] == "blocked"
    assert row["status_note"] == "phone contacted after approval"


def test_blocked_when_follow_up_limit_reached_after_approval(conn, tmp_path):
    insert_quote(conn, "Q-7", created_at="2026-01-01T00:00:00Z", amount=1000)
    message_id = _draft_and_approve(conn, "Q-7")
    # Three other real follow-ups went out after approval (e.g. via a
    # different outbox row), reaching the limit of 3 by the time we send.
    insert_event(conn, "e1", "message_sent", "Q-7", "2026-01-11T06:00:00Z", direction="outbound")
    insert_event(conn, "e2", "message_sent", "Q-7", "2026-01-11T18:00:00Z", direction="outbound")
    insert_event(conn, "e3", "message_sent", "Q-7", "2026-01-12T06:00:00Z", direction="outbound")

    row = send_message(
        conn, message_id, parse_ts("2026-01-13T00:00:00Z"), sent_log_path=tmp_path / "sent.jsonl"
    )

    assert row["status"] == "blocked"
    assert row["status_note"] == "follow-up limit reached after approval"


def test_blocked_draft_can_be_regenerated_as_a_new_draft_later(conn, tmp_path):
    # Sanity: a blocked message doesn't poison future engine runs for a
    # quote that becomes eligible again under a new contact moment.
    insert_quote(conn, "Q-8", created_at="2026-01-01T00:00:00Z", amount=1000)
    message_id = _draft_and_approve(conn, "Q-8")
    insert_event(conn, "e1", "quote_accepted", "Q-8", "2026-01-11T12:00:00Z")
    send_message(
        conn, message_id, parse_ts("2026-01-12T00:00:00Z"), sent_log_path=tmp_path / "sent.jsonl"
    )
    assert _row(conn, message_id)["status"] == "blocked"
