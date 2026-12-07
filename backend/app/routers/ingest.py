from fastapi import APIRouter

from app.ingest import run_ingest

router = APIRouter(prefix="/ingest", tags=["ingest"])


@router.post("/run")
def ingest_run():
    """Load quotes.json and events.jsonl into SQLite and return a summary.

    Safe to call repeatedly: quotes are keyed by id and events by event_id,
    so re-running never adds duplicate rows.
    """
    return run_ingest()
