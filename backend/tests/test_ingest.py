from pathlib import Path

from app.db import get_connection
from app.ingest import run_ingest

FIXTURES = Path(__file__).resolve().parent / "fixtures"
QUOTES_FIXTURE = FIXTURES / "quotes.json"
EVENTS_FIXTURE = FIXTURES / "events.jsonl"


def _ingest(tmp_path, run=1):
    db_path = tmp_path / "test.db"
    summary = None
    for _ in range(run):
        summary = run_ingest(
            quotes_path=QUOTES_FIXTURE,
            events_path=EVENTS_FIXTURE,
            db_path=db_path,
        )
    return summary, db_path


def test_first_run_counts(tmp_path):
    summary, _ = _ingest(tmp_path, run=1)

    assert summary["quotes"]["total_records"] == 3
    assert summary["quotes"]["inserted"] == 2
    assert summary["quotes"]["invalid_skipped"] == 1
    assert summary["quotes"]["duplicates_skipped"] == 0

    assert summary["events"]["total_lines"] == 6
    assert summary["events"]["inserted"] == 3
    assert summary["events"]["duplicates_skipped"] == 1
    assert summary["events"]["invalid_skipped"] == 2


def test_running_twice_does_not_add_anything_new(tmp_path):
    _ingest(tmp_path, run=1)
    second_summary, db_path = _ingest(tmp_path, run=1)

    assert second_summary["quotes"]["inserted"] == 0
    assert second_summary["quotes"]["duplicates_skipped"] == 2

    assert second_summary["events"]["inserted"] == 0
    assert second_summary["events"]["duplicates_skipped"] == 4

    conn = get_connection(db_path)
    quote_count = conn.execute("SELECT COUNT(*) AS c FROM quotes").fetchone()["c"]
    event_count = conn.execute("SELECT COUNT(*) AS c FROM events").fetchone()["c"]
    conn.close()

    assert quote_count == 2
    assert event_count == 3


def test_duplicate_event_is_stored_only_once(tmp_path):
    _, db_path = _ingest(tmp_path, run=1)

    conn = get_connection(db_path)
    rows = conn.execute("SELECT * FROM events WHERE event_id = ?", ("e1",)).fetchall()
    conn.close()

    assert len(rows) == 1


def test_broken_and_incomplete_lines_are_skipped_not_stored(tmp_path):
    _, db_path = _ingest(tmp_path, run=1)

    conn = get_connection(db_path)
    # "this is not json" has no event_id to look up; confirm total row count
    # only reflects the 3 valid, unique lines.
    total = conn.execute("SELECT COUNT(*) AS c FROM events").fetchone()["c"]
    missing_field_row = conn.execute(
        "SELECT * FROM events WHERE event_id = ?", ("e3",)
    ).fetchone()
    conn.close()

    assert total == 3
    assert missing_field_row is None


def test_unknown_event_type_and_unknown_quote_are_still_stored(tmp_path):
    _, db_path = _ingest(tmp_path, run=1)

    conn = get_connection(db_path)
    row = conn.execute("SELECT * FROM events WHERE event_id = ?", ("e2",)).fetchone()
    conn.close()

    assert row is not None
    assert row["type"] == "mystery_event"
    assert row["quote_id"] == "Q-999"


def test_quote_raw_json_preserves_original_record(tmp_path):
    import json

    _, db_path = _ingest(tmp_path, run=1)

    conn = get_connection(db_path)
    row = conn.execute("SELECT * FROM quotes WHERE id = ?", ("Q-1",)).fetchone()
    conn.close()

    stored = json.loads(row["raw_json"])
    assert stored["id"] == "Q-1"
    assert stored["customer_name"] == "Alice"
