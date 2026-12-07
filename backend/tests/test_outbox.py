from app.outbox import generate_drafts, stop_draft
from app.state import parse_ts
from tests.conftest import insert_event, insert_quote


def _outbox_row(conn, quote_id):
    return conn.execute(
        "SELECT * FROM outbox WHERE quote_id = ?", (quote_id,)
    ).fetchone()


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
