import json

import pytest

from app.outbox import approve_draft, generate_drafts
from app.policy import evaluate_quotes
from app.sending import OutboxMessageNotApproved, send_message
from app.state import compute_all_quote_states, parse_ts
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


def test_send_uses_the_passed_now_not_the_real_clock(conn, tmp_path):
    insert_quote(
        conn, "Q-9", created_at="2026-08-01T00:00:00Z", amount=1000, customer_phone="+9",
    )
    generate_drafts(conn, parse_ts("2026-08-16T00:00:00Z"))
    message_id = conn.execute(
        "SELECT id FROM outbox WHERE quote_id = 'Q-9'"
    ).fetchone()["id"]
    approve_draft(conn, message_id, parse_ts("2026-08-16T12:00:00Z"))

    # Before sending: no contact yet, no follow-ups sent.
    before = {
        s["quote_id"]: s
        for s in compute_all_quote_states(conn, parse_ts("2026-08-17T00:00:00Z"))
    }["Q-9"]
    assert before["last_contact_at"] is None
    assert before["follow_ups_sent"] == 0

    send_at = parse_ts("2026-08-17T14:00:00Z")
    sent_row = send_message(conn, message_id, send_at, sent_log_path=tmp_path / "sent.jsonl")
    assert sent_row["status"] == "sent"

    # The event and the sent.jsonl record must carry the passed `now`,
    # not whatever the real wall clock happened to be during the test.
    event = conn.execute(
        "SELECT timestamp FROM events WHERE quote_id = ? AND type = 'message_sent'", ("Q-9",)
    ).fetchone()
    assert event["timestamp"] == "2026-08-17T14:00:00Z"

    log_record = json.loads((tmp_path / "sent.jsonl").read_text().splitlines()[0])
    assert log_record["sent_at"] == "2026-08-17T14:00:00Z"

    # The next day: the contact and the phone cooldown both show it.
    state_18 = {
        s["quote_id"]: s
        for s in compute_all_quote_states(conn, parse_ts("2026-08-18T00:00:00Z"))
    }["Q-9"]
    assert state_18["last_contact_at"] == "2026-08-17T14:00:00Z"
    assert state_18["phone_last_message_at"] == "2026-08-17T14:00:00Z"

    not_eligible_18 = {
        e["quote_id"]: e["not_eligible_reason"]
        for e in evaluate_quotes(conn, parse_ts("2026-08-18T00:00:00Z"))["not_eligible"]
    }
    assert not_eligible_18["Q-9"] == "contacted in the last 48 hours"

    # Three days on: cooldown has passed, and the follow-up count is one
    # higher than before sending.
    state_20 = {
        s["quote_id"]: s
        for s in compute_all_quote_states(conn, parse_ts("2026-08-20T00:00:00Z"))
    }["Q-9"]
    assert state_20["follow_ups_sent"] == before["follow_ups_sent"] + 1

    not_eligible_20 = {
        e["quote_id"]: e["not_eligible_reason"]
        for e in evaluate_quotes(conn, parse_ts("2026-08-20T00:00:00Z"))["not_eligible"]
    }
    assert not_eligible_20.get("Q-9") != "contacted in the last 48 hours"
