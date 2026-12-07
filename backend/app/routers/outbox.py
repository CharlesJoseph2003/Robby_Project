from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.db import get_connection
from app.outbox import (
    OUTBOX_STATUSES,
    OutboxMessageNotDraft,
    OutboxMessageNotFound,
    approve_draft,
    generate_drafts,
    list_outbox,
    stop_draft,
)
from app.sending import OutboxMessageNotApproved, send_message
from app.state import resolve_now, to_iso

router = APIRouter(prefix="/outbox", tags=["outbox"])

_NOW_DESCRIPTION = "ISO8601 timestamp to evaluate/act as of; defaults to the current time"


class ApproveRequest(BaseModel):
    message_text: Optional[str] = None


@router.post("/drafts")
def create_drafts(
    now: Optional[str] = Query(
        None, description="ISO8601 timestamp to evaluate follow-ups as of; defaults to the current time"
    )
):
    """Draft an outbox message for every quote the policy ranks as a
    follow-up as of `now`. Safe to call repeatedly: a quote/last-contact
    pair that already has a draft is left alone."""
    try:
        now_dt = resolve_now(now)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid 'now' timestamp; expected ISO8601")

    conn = get_connection()
    try:
        result = generate_drafts(conn, now_dt)
    finally:
        conn.close()

    return {"now": to_iso(now_dt), **result}


@router.get("")
def get_outbox(status: Optional[str] = Query(None, description="Filter by status, e.g. ?status=draft")):
    """Return every outbox message, optionally filtered by status."""
    if status is not None and status not in OUTBOX_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status {status!r}; expected one of {sorted(OUTBOX_STATUSES)}",
        )

    conn = get_connection()
    try:
        messages = list_outbox(conn, status)
    finally:
        conn.close()

    return {"count": len(messages), "messages": messages}


@router.post("/{message_id}/approve")
def approve(message_id: str, body: Optional[ApproveRequest] = None):
    """Approve a draft so it can be sent later. Pass `message_text` to use
    the reviewer's own wording instead of the template. Only a message
    still in 'draft' status can be approved."""
    conn = get_connection()
    try:
        message_text = body.message_text if body else None
        row = approve_draft(conn, message_id, datetime.now(timezone.utc), message_text)
    except OutboxMessageNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except OutboxMessageNotDraft as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    finally:
        conn.close()

    return row


@router.post("/{message_id}/send")
def send(message_id: str, now: Optional[str] = Query(None, description=_NOW_DESCRIPTION)):
    """Send an approved message: claims it atomically (so a double click
    or a race sends it once), re-checks it's still eligible, and either
    sends it (recording a message_sent event + a sent.jsonl line) or
    blocks it with why. Only a message in 'approved' status can be sent.

    `now` is used for the message_sent event's timestamp, the sent.jsonl
    record, and the eligibility re-check -- same as every other endpoint
    that takes it; it defaults to the current time, not a hardcoded
    "real" clock read elsewhere in the handler."""
    try:
        now_dt = resolve_now(now)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid 'now' timestamp; expected ISO8601")

    conn = get_connection()
    try:
        row = send_message(conn, message_id, now_dt)
    except OutboxMessageNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except OutboxMessageNotApproved as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    finally:
        conn.close()

    return row


@router.post("/{message_id}/stop")
def stop(message_id: str):
    """Stop a draft -- it will never be sent, and won't be recreated by a
    later engine run. Only a message still in 'draft' status can be
    stopped."""
    conn = get_connection()
    try:
        row = stop_draft(conn, message_id, datetime.now(timezone.utc))
    except OutboxMessageNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except OutboxMessageNotDraft as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    finally:
        conn.close()

    return row
