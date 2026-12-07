from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.db import get_connection
from app.policy import evaluate_quotes
from app.state import compute_all_quote_states, parse_ts, to_iso

router = APIRouter(prefix="/quotes", tags=["quotes"])

_NOW_DESCRIPTION = "ISO8601 timestamp to evaluate as of; defaults to the current time"


def _resolve_now(now: Optional[str]) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    now_dt = parse_ts(now)
    if now_dt is None:
        raise HTTPException(status_code=400, detail="Invalid 'now' timestamp; expected ISO8601")
    return now_dt


@router.get("/state")
def get_quotes_state(now: Optional[str] = Query(None, description=_NOW_DESCRIPTION)):
    """Return the derived state of every quote as of `now`."""
    now_dt = _resolve_now(now)

    conn = get_connection()
    try:
        states = compute_all_quote_states(conn, now_dt)
    finally:
        conn.close()

    return {"now": to_iso(now_dt), "quotes": states}


@router.get("/followups")
def get_quote_followups(now: Optional[str] = Query(None, description=_NOW_DESCRIPTION)):
    """Return the ranked follow-up list and the ineligible list, as of `now`."""
    now_dt = _resolve_now(now)

    conn = get_connection()
    try:
        result = evaluate_quotes(conn, now_dt)
    finally:
        conn.close()

    return {"now": to_iso(now_dt), **result}
