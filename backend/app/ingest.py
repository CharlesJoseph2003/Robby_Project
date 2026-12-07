"""Load quotes.json and events.jsonl into SQLite.

This step only loads data as-is:
- quotes are stored one row per quote, keyed by id, with the original
  record preserved in raw_json.
- events are stored one row per event, keyed by event_id so duplicate
  events (whether repeated in the file or re-ingested on a later run)
  are only ever stored once. Events are kept exactly as received,
  including unknown/unexpected types and events that reference a quote
  id we don't have a quote row for. Nothing is reordered here.
- a quote record missing its id, or an event line that is broken JSON
  or missing a required field, is skipped and counted, not raised.
"""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app.config import settings
from app.db import get_connection, init_db

REQUIRED_EVENT_FIELDS = ("event_id", "type", "quote_id", "timestamp")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_quotes(conn: sqlite3.Connection, path: Path) -> dict:
    summary = {
        "source_file": str(path),
        "found": path.exists(),
        "total_records": 0,
        "inserted": 0,
        "duplicates_skipped": 0,
        "invalid_skipped": 0,
    }
    if not path.exists():
        return summary

    try:
        records = json.loads(path.read_text())
    except json.JSONDecodeError:
        summary["parse_error"] = True
        return summary

    if not isinstance(records, list):
        records = [records]

    ingested_at = _now()
    cur = conn.cursor()
    for record in records:
        summary["total_records"] += 1
        if not isinstance(record, dict) or not record.get("id"):
            summary["invalid_skipped"] += 1
            continue

        cur.execute(
            """
            INSERT OR IGNORE INTO quotes (
                id, customer_name, customer_phone, tech_name, amount,
                status, created_at, last_contact_at, raw_json, ingested_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.get("id"),
                record.get("customer_name"),
                record.get("customer_phone"),
                record.get("tech_name"),
                record.get("amount"),
                record.get("status"),
                record.get("created_at"),
                record.get("last_contact_at"),
                json.dumps(record, sort_keys=True),
                ingested_at,
            ),
        )
        if cur.rowcount == 1:
            summary["inserted"] += 1
        else:
            summary["duplicates_skipped"] += 1

    conn.commit()
    return summary


def load_events(conn: sqlite3.Connection, path: Path) -> dict:
    summary = {
        "source_file": str(path),
        "found": path.exists(),
        "total_lines": 0,
        "inserted": 0,
        "duplicates_skipped": 0,
        "invalid_skipped": 0,
    }
    if not path.exists():
        return summary

    ingested_at = _now()
    cur = conn.cursor()
    with path.open() as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line:
                continue

            summary["total_lines"] += 1
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                summary["invalid_skipped"] += 1
                continue

            if not isinstance(event, dict) or any(
                not event.get(field) for field in REQUIRED_EVENT_FIELDS
            ):
                summary["invalid_skipped"] += 1
                continue

            cur.execute(
                """
                INSERT OR IGNORE INTO events (
                    event_id, type, quote_id, timestamp, raw_json, ingested_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    event["event_id"],
                    event["type"],
                    event["quote_id"],
                    event["timestamp"],
                    json.dumps(event, sort_keys=True),
                    ingested_at,
                ),
            )
            if cur.rowcount == 1:
                summary["inserted"] += 1
            else:
                summary["duplicates_skipped"] += 1

    conn.commit()
    return summary


def run_ingest(
    quotes_path: Optional[Path] = None,
    events_path: Optional[Path] = None,
    db_path: Optional[Path] = None,
) -> dict:
    quotes_path = Path(quotes_path) if quotes_path else settings.quotes_file
    events_path = Path(events_path) if events_path else settings.events_file
    resolved_db_path = Path(db_path) if db_path else settings.db_path

    conn = get_connection(resolved_db_path)
    try:
        init_db(conn)
        quotes_summary = load_quotes(conn, quotes_path)
        events_summary = load_events(conn, events_path)
    finally:
        conn.close()

    return {
        "ran_at": _now(),
        "db_path": str(resolved_db_path),
        "quotes": quotes_summary,
        "events": events_summary,
    }
