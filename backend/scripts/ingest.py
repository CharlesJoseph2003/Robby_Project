#!/usr/bin/env python3
"""CLI: load quotes.json and events.jsonl into SQLite, print a summary.

Usage (from backend/, with venv active):
    python scripts/ingest.py

Re-running is safe: quotes are keyed by id and events by event_id, so
nothing is added a second time.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.ingest import run_ingest  # noqa: E402


def main() -> None:
    summary = run_ingest()
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
