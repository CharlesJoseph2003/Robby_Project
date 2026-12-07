# Backend (FastAPI)

## Setup

```bash
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
source venv/bin/activate
uvicorn app.main:app --reload
```

API available at http://localhost:8000, docs at http://localhost:8000/docs.

## Ingest

Loads `quotes.json` and `events.jsonl` (expected at the repo root, one level
up from `backend/`) into a SQLite db at `backend/data/app.db`. Quotes are
keyed by `id`, events by `event_id`, so running it again never adds
duplicates — each row is INSERT OR IGNORE against its key. Broken JSON
lines or records missing a required field are skipped and counted, not
raised. Event rows keep the original record (including unknown types and
quote ids not present in quotes.json) in `raw_json`; nothing is reordered
at this step.

CLI:

```bash
source venv/bin/activate
python scripts/ingest.py
```

API:

```bash
curl -X POST http://localhost:8000/ingest/run
```

Both return the same JSON summary (records seen / inserted / duplicates
skipped / invalid skipped, for quotes and events separately).

## Tests

```bash
source venv/bin/activate
pytest
```
