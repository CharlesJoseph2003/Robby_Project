import sqlite3
from pathlib import Path
from typing import Optional

from app.config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS quotes (
    id TEXT PRIMARY KEY,
    customer_name TEXT,
    customer_phone TEXT,
    tech_name TEXT,
    amount REAL,
    status TEXT,
    created_at TEXT,
    last_contact_at TEXT,
    raw_json TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    type TEXT NOT NULL,
    quote_id TEXT,
    timestamp TEXT,
    raw_json TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_quote_id ON events (quote_id);
CREATE INDEX IF NOT EXISTS idx_events_type ON events (type);

CREATE TABLE IF NOT EXISTS outbox (
    id TEXT PRIMARY KEY,
    quote_id TEXT NOT NULL,
    customer_name TEXT,
    customer_phone TEXT,
    tech_name TEXT,
    reason TEXT,
    follow_up_number INTEGER,
    message_text TEXT,
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN (
            'draft', 'approved', 'sending', 'stopped', 'cancelled', 'sent', 'blocked'
        )),
    status_note TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path is not None else settings.db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()
