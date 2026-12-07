import sqlite3

import pytest

from app.outbox import (
    OutboxMessageNotDraft,
    OutboxMessageNotFound,
    approve_draft,
    generate_drafts,
    list_outbox,
    make_outbox_id,
    stop_draft,
)
from app.state import parse_ts
from app.templates import build_message
from tests.conftest import insert_event, insert_quote


def test_make_outbox_id_with_a_last_contact():
    assert make_outbox_id("Q-1012", "2026-08-07T01:00:00Z") == "Q-1012:after:2026-08-07T01:00:00Z"


def test_make_outbox_id_with_no_last_contact():
    assert make_outbox_id("Q-1010", None) == "Q-1010:after:none"


_INSERT_SQL = """
    INSERT INTO outbox (
        id, quote_id, customer_name, customer_phone, tech_name, reason,
        follow_up_number, message_text, status, status_note, created_at, updated_at
    ) VALUES (
        :id, :quote_id, :customer_name, :customer_phone, :tech_name, :reason,
        :follow_up_number, :message_text, :status, :status_note, :created_at, :updated_at
    )
"""

_INSERT_OR_IGNORE_SQL = _INSERT_SQL.replace("INSERT INTO", "INSERT OR IGNORE INTO")


def _row(**overrides):
    row = {
        "id": make_outbox_id("Q-1010", None),
        "quote_id": "Q-1010",
        "customer_name": "Bill Boone",
        "customer_phone": "+19175552010",
        "tech_name": "Zach",
        "reason": "Never opened since it was sent on Aug 2",
        "follow_up_number": 1,
        "message_text": "Making sure your quote came through: [QUOTE LINK]",
        "status": "draft",
        "status_note": None,
        "created_at": "2026-08-16T00:00:00Z",
        "updated_at": "2026-08-16T00:00:00Z",
    }
    row.update(overrides)
    return row


def test_inserting_the_same_id_twice_keeps_one_row(conn):
    row = _row()
    conn.execute(_INSERT_OR_IGNORE_SQL, row)
    conn.execute(_INSERT_OR_IGNORE_SQL, row)
    conn.commit()

    count = conn.execute(
        "SELECT COUNT(*) AS c FROM outbox WHERE id = ?", (row["id"],)
    ).fetchone()["c"]
    assert count == 1


def test_duplicate_id_violates_the_primary_key_without_or_ignore(conn):
    row = _row()
    conn.execute(_INSERT_SQL, row)
    conn.commit()

    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(_INSERT_SQL, row)


def test_status_outside_the_allowed_set_is_rejected(conn):
    row = _row(status="whatever")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(_INSERT_SQL, row)


# --- generate_drafts: turning the policy's follow-ups into outbox rows --


def test_generate_drafts_creates_one_row_per_follow_up(conn):
    insert_quote(
        conn, "Q-1", created_at="2026-01-01T00:00:00Z", amount=1000,
        customer_phone="+1", customer_name="Alice Able", tech_name="Zach",
    )
    insert_quote(
        conn, "Q-2", created_at="2026-01-01T00:00:00Z", amount=1000,
        customer_phone="+2", customer_name="Bob Baker", tech_name="Ridge",
    )
    # Viewed but never contacted -> "viewed" reason, still follow-up #1
    # (a real contact would itself count as a follow-up already sent).
    insert_event(conn, "e1", "quote_viewed", "Q-2", "2026-01-06T00:00:00Z")

    now = parse_ts("2026-01-10T00:00:00Z")
    result = generate_drafts(conn, now)

    assert result["follow_ups_considered"] == 2
    assert result["drafts_created"] == 2
    assert result["drafts_already_existed"] == 0

    rows = conn.execute("SELECT * FROM outbox ORDER BY quote_id").fetchall()
    assert len(rows) == 2

    q1 = next(r for r in rows if r["quote_id"] == "Q-1")
    assert q1["id"] == "Q-1:after:none"
    assert q1["reason"].startswith("Never opened")
    assert q1["follow_up_number"] == 1
    assert q1["status"] == "draft"
    assert q1["message_text"] == build_message("never_opened", 1, "Alice Able", "Zach")

    q2 = next(r for r in rows if r["quote_id"] == "Q-2")
    assert q2["id"] == "Q-2:after:none"
    assert q2["reason"].startswith("Viewed")
    assert q2["follow_up_number"] == 1
    assert q2["message_text"] == build_message("viewed", 1, "Bob Baker", "Ridge")


def test_generate_drafts_is_idempotent(conn):
    insert_quote(conn, "Q-3", created_at="2026-01-01T00:00:00Z", amount=1000)
    now = parse_ts("2026-01-10T00:00:00Z")

    first = generate_drafts(conn, now)
    second = generate_drafts(conn, now)

    assert first["drafts_created"] == 1
    assert second["drafts_created"] == 0
    assert second["drafts_already_existed"] == 1

    total = conn.execute("SELECT COUNT(*) AS c FROM outbox").fetchone()["c"]
    assert total == 1


def test_generate_drafts_only_covers_quotes_with_a_follow_up(conn):
    # Closed -> not eligible, no draft at all.
    insert_quote(conn, "Q-4", created_at="2026-01-01T00:00:00Z", status="accepted")
    now = parse_ts("2026-01-10T00:00:00Z")

    result = generate_drafts(conn, now)

    assert result["follow_ups_considered"] == 0
    assert result["drafts_created"] == 0
    total = conn.execute("SELECT COUNT(*) AS c FROM outbox").fetchone()["c"]
    assert total == 0


def test_generate_drafts_after_new_contact_creates_a_new_row_not_a_duplicate(conn):
    insert_quote(conn, "Q-5", created_at="2026-01-01T00:00:00Z", amount=1000)

    first_now = parse_ts("2026-01-10T00:00:00Z")
    first = generate_drafts(conn, first_now)
    assert first["drafts_created"] == 1

    # A real outbound message now happens -- last_contact_at changes, so
    # the next follow-up must get a new id, not collide with the first.
    insert_event(conn, "e1", "message_sent", "Q-5", "2026-01-12T00:00:00Z")
    second_now = parse_ts("2026-01-20T00:00:00Z")
    second = generate_drafts(conn, second_now)

    assert second["drafts_created"] == 1
    assert second["drafts_already_existed"] == 0

    rows = conn.execute(
        "SELECT id, follow_up_number FROM outbox WHERE quote_id = ? ORDER BY created_at", ("Q-5",)
    ).fetchall()
    assert [r["id"] for r in rows] == ["Q-5:after:none", "Q-5:after:2026-01-12T00:00:00Z"]
    assert [r["follow_up_number"] for r in rows] == [1, 2]


# --- cancelling stale drafts --------------------------------------------


def _outbox_row(conn, quote_id):
    return conn.execute(
        "SELECT * FROM outbox WHERE quote_id = ?", (quote_id,)
    ).fetchone()


def test_draft_is_cancelled_when_quote_becomes_closed(conn):
    insert_quote(conn, "Q-6", created_at="2026-01-01T00:00:00Z", amount=1000)
    first_now = parse_ts("2026-01-10T00:00:00Z")
    first = generate_drafts(conn, first_now)
    assert first["drafts_created"] == 1
    assert first["drafts_cancelled"] == 0

    insert_event(conn, "e1", "quote_accepted", "Q-6", "2026-01-12T00:00:00Z")
    second_now = parse_ts("2026-01-15T00:00:00Z")
    second = generate_drafts(conn, second_now)

    assert second["drafts_created"] == 0
    assert second["drafts_cancelled"] == 1

    row = _outbox_row(conn, "Q-6")
    assert row["status"] == "cancelled"
    assert row["status_note"] == "closed status"


def test_draft_is_cancelled_when_customer_starts_waiting(conn):
    insert_quote(conn, "Q-7", created_at="2026-01-01T00:00:00Z", amount=1000)
    first_now = parse_ts("2026-01-10T00:00:00Z")
    generate_drafts(conn, first_now)

    insert_event(conn, "e1", "customer_replied", "Q-7", "2026-01-12T00:00:00Z")
    second_now = parse_ts("2026-01-15T00:00:00Z")
    second = generate_drafts(conn, second_now)

    assert second["drafts_cancelled"] == 1
    row = _outbox_row(conn, "Q-7")
    assert row["status"] == "cancelled"
    assert row["status_note"] == "customer waiting"


def test_only_draft_status_rows_are_touched_by_cancellation(conn):
    insert_quote(conn, "Q-8", created_at="2026-01-01T00:00:00Z", amount=1000)
    first_now = parse_ts("2026-01-10T00:00:00Z")
    generate_drafts(conn, first_now)

    row = _outbox_row(conn, "Q-8")
    conn.execute(
        "UPDATE outbox SET status = 'approved', status_note = NULL WHERE id = ?", (row["id"],)
    )
    conn.commit()

    # Quote now closes -- but the message was already approved by a
    # person, so this sweep must leave it alone.
    insert_event(conn, "e1", "quote_accepted", "Q-8", "2026-01-12T00:00:00Z")
    second_now = parse_ts("2026-01-15T00:00:00Z")
    second = generate_drafts(conn, second_now)

    assert second["drafts_cancelled"] == 0
    row_after = _outbox_row(conn, "Q-8")
    assert row_after["status"] == "approved"
    assert row_after["status_note"] is None


def test_draft_is_not_cancelled_while_quote_still_on_follow_up_list(conn):
    insert_quote(conn, "Q-9", created_at="2026-01-01T00:00:00Z", amount=1000)
    now = parse_ts("2026-01-10T00:00:00Z")
    generate_drafts(conn, now)

    # Re-running at the same "now" -- quote is still on the list.
    second = generate_drafts(conn, now)
    assert second["drafts_cancelled"] == 0
    assert _outbox_row(conn, "Q-9")["status"] == "draft"


def test_draft_is_cancelled_when_it_loses_phone_ranking(conn):
    insert_quote(
        conn, "Q-10-small", created_at="2026-01-01T00:00:00Z", amount=1000, customer_phone="+10"
    )
    now = parse_ts("2026-01-10T00:00:00Z")
    generate_drafts(conn, now)
    assert _outbox_row(conn, "Q-10-small")["status"] == "draft"

    # A bigger quote for the same phone shows up -> the small one loses
    # the ranking and its draft must be cancelled with that reason.
    insert_quote(
        conn, "Q-10-big", created_at="2026-01-11T00:00:00Z", amount=20000, customer_phone="+10"
    )
    second_now = parse_ts("2026-01-15T00:00:00Z")
    second = generate_drafts(conn, second_now)

    assert second["drafts_cancelled"] == 1
    row = _outbox_row(conn, "Q-10-small")
    assert row["status"] == "cancelled"
    assert row["status_note"] == "another quote for this customer goes first"
    assert _outbox_row(conn, "Q-10-big")["status"] == "draft"


# --- approve / stop / list -----------------------------------------------


def test_approve_marks_approved_and_keeps_template_text_by_default(conn):
    insert_quote(conn, "Q-20", created_at="2026-01-01T00:00:00Z", amount=1000)
    generate_drafts(conn, parse_ts("2026-01-10T00:00:00Z"))
    message_id = _outbox_row(conn, "Q-20")["id"]
    original_text = _outbox_row(conn, "Q-20")["message_text"]

    row = approve_draft(conn, message_id, parse_ts("2026-01-11T00:00:00Z"))

    assert row["status"] == "approved"
    assert row["message_text"] == original_text


def test_approve_with_custom_wording_replaces_the_template_text(conn):
    insert_quote(conn, "Q-21", created_at="2026-01-01T00:00:00Z", amount=1000)
    generate_drafts(conn, parse_ts("2026-01-10T00:00:00Z"))
    message_id = _outbox_row(conn, "Q-21")["id"]

    row = approve_draft(
        conn, message_id, parse_ts("2026-01-11T00:00:00Z"), message_text="Hi there, custom note."
    )

    assert row["status"] == "approved"
    assert row["message_text"] == "Hi there, custom note."


def test_approve_unknown_id_raises_not_found(conn):
    with pytest.raises(OutboxMessageNotFound):
        approve_draft(conn, "Q-999:after:none", parse_ts("2026-01-11T00:00:00Z"))


def test_approve_non_draft_raises_and_changes_nothing(conn):
    insert_quote(conn, "Q-22", created_at="2026-01-01T00:00:00Z", amount=1000)
    generate_drafts(conn, parse_ts("2026-01-10T00:00:00Z"))
    message_id = _outbox_row(conn, "Q-22")["id"]
    approve_draft(conn, message_id, parse_ts("2026-01-11T00:00:00Z"))  # now "approved"

    before = dict(_outbox_row(conn, "Q-22"))
    with pytest.raises(OutboxMessageNotDraft):
        approve_draft(conn, message_id, parse_ts("2026-01-12T00:00:00Z"), message_text="edit")

    after = dict(_outbox_row(conn, "Q-22"))
    assert after == before


def test_stop_marks_stopped(conn):
    insert_quote(conn, "Q-23", created_at="2026-01-01T00:00:00Z", amount=1000)
    generate_drafts(conn, parse_ts("2026-01-10T00:00:00Z"))
    message_id = _outbox_row(conn, "Q-23")["id"]

    row = stop_draft(conn, message_id, parse_ts("2026-01-11T00:00:00Z"))
    assert row["status"] == "stopped"


def test_stopped_draft_is_never_recreated_by_a_later_engine_run(conn):
    insert_quote(conn, "Q-24", created_at="2026-01-01T00:00:00Z", amount=1000)
    generate_drafts(conn, parse_ts("2026-01-10T00:00:00Z"))
    message_id = _outbox_row(conn, "Q-24")["id"]
    stop_draft(conn, message_id, parse_ts("2026-01-11T00:00:00Z"))

    result = generate_drafts(conn, parse_ts("2026-01-12T00:00:00Z"))
    assert result["drafts_created"] == 0

    row = _outbox_row(conn, "Q-24")
    assert row["status"] == "stopped"
    total = conn.execute(
        "SELECT COUNT(*) AS c FROM outbox WHERE quote_id = ?", ("Q-24",)
    ).fetchone()["c"]
    assert total == 1


def test_stop_unknown_id_raises_not_found(conn):
    with pytest.raises(OutboxMessageNotFound):
        stop_draft(conn, "Q-999:after:none", parse_ts("2026-01-11T00:00:00Z"))


def test_stop_non_draft_raises_and_changes_nothing(conn):
    insert_quote(conn, "Q-25", created_at="2026-01-01T00:00:00Z", amount=1000)
    generate_drafts(conn, parse_ts("2026-01-10T00:00:00Z"))
    message_id = _outbox_row(conn, "Q-25")["id"]
    stop_draft(conn, message_id, parse_ts("2026-01-11T00:00:00Z"))  # now "stopped"

    before = dict(_outbox_row(conn, "Q-25"))
    with pytest.raises(OutboxMessageNotDraft):
        stop_draft(conn, message_id, parse_ts("2026-01-12T00:00:00Z"))

    after = dict(_outbox_row(conn, "Q-25"))
    assert after == before


def test_list_outbox_returns_everything_with_no_filter(conn):
    insert_quote(conn, "Q-26", created_at="2026-01-01T00:00:00Z", amount=1000)
    insert_quote(conn, "Q-27", created_at="2026-01-01T00:00:00Z", amount=1000)
    generate_drafts(conn, parse_ts("2026-01-10T00:00:00Z"))

    messages = list_outbox(conn)
    ids = {m["quote_id"] for m in messages}
    assert {"Q-26", "Q-27"}.issubset(ids)


def test_list_outbox_filters_by_status(conn):
    insert_quote(conn, "Q-28", created_at="2026-01-01T00:00:00Z", amount=1000)
    insert_quote(conn, "Q-29", created_at="2026-01-01T00:00:00Z", amount=1000)
    generate_drafts(conn, parse_ts("2026-01-10T00:00:00Z"))
    message_id = _outbox_row(conn, "Q-28")["id"]
    approve_draft(conn, message_id, parse_ts("2026-01-11T00:00:00Z"))

    drafts = list_outbox(conn, status="draft")
    approved = list_outbox(conn, status="approved")

    assert all(m["status"] == "draft" for m in drafts)
    assert any(m["quote_id"] == "Q-29" for m in drafts)
    assert len(approved) == 1
    assert approved[0]["quote_id"] == "Q-28"


def test_outbox_id_with_colons_round_trips(conn):
    insert_quote(conn, "Q-30", created_at="2026-01-01T00:00:00Z", amount=1000)
    insert_event(conn, "e1", "message_sent", "Q-30", "2026-01-02T00:00:00Z")
    generate_drafts(conn, parse_ts("2026-01-10T00:00:00Z"))

    message_id = _outbox_row(conn, "Q-30")["id"]
    assert ":" in message_id

    row = stop_draft(conn, message_id, parse_ts("2026-01-11T00:00:00Z"))
    assert row["id"] == message_id
    assert row["status"] == "stopped"
