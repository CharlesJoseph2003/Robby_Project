from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.db import get_connection
from app.state import compute_all_quote_states, parse_ts, to_iso

router = APIRouter(prefix="/quotes", tags=["quotes"])


@router.get("/state")
def get_quotes_state(
    now: Optional[str] = Query(
        None, description="ISO8601 timestamp to evaluate state as of; defaults to the current time"
    )
):
    """Return the derived state of every quote as of `now`."""
    if now is None:
        now_dt = datetime.now(timezone.utc)
    else:
        now_dt = parse_ts(now)
        if now_dt is None:
            raise HTTPException(
                status_code=400, detail="Invalid 'now' timestamp; expected ISO8601"
            )

    conn = get_connection()
    try:
        states = compute_all_quote_states(conn, now_dt)
    finally:
        conn.close()

    return {"now": to_iso(now_dt), "quotes": states}
