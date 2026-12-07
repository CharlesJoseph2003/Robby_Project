import json
import sqlite3

import pytest

from app.db import get_connection, init_db


@pytest.fixture()
def conn(tmp_path):
    c = get_connection(tmp_path / "test.db")
    init_db(c)
    yield c
    c.close()


def insert_quote(
    conn: sqlite3.Connection,
    id,
    created_at,
    status="open",
    last_contact_at=None,
    customer_phone=None,
    amount=100,
    customer_name="Test Customer",
    tech_name="Test Tech",
):
    conn.execute(
        """
        INSERT INTO quotes (
            id, customer_name, customer_phone, tech_name, amount,
            status, created_at, last_contact_at, raw_json, ingested_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            id,
            customer_name,
            customer_phone,
            tech_name,
            amount,
            status,
            created_at,
            last_contact_at,
            "{}",
            "2026-01-01T00:00:00Z",
        ),
    )
    conn.commit()


def insert_event(conn: sqlite3.Connection, event_id, type_, quote_id, timestamp, **extra):
    raw = {
        "event_id": event_id,
        "type": type_,
        "quote_id": quote_id,
        "timestamp": timestamp,
        **extra,
    }
    conn.execute(
        """
        INSERT INTO events (event_id, type, quote_id, timestamp, raw_json, ingested_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (event_id, type_, quote_id, timestamp, json.dumps(raw), "2026-01-01T00:00:00Z"),
    )
    conn.commit()
