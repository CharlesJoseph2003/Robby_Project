import json
import sqlite3

import pytest

from app.db import get_connection, init_db
from app.state import compute_all_quote_states, parse_ts


@pytest.fixture()
def conn(tmp_path):
    c = get_connection(tmp_path / "state_test.db")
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
            "Test Customer",
            customer_phone,
            "Test Tech",
            100,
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


def state_for(conn, now_str, quote_id):
    now = parse_ts(now_str)
    states = compute_all_quote_states(conn, now)
    return next(s for s in states if s["quote_id"] == quote_id)


def test_quote_sent_at_falls_back_to_created_at_when_no_quote_sent_event(conn):
    insert_quote(conn, "Q-A", created_at="2026-01-01T00:00:00Z")
    s = state_for(conn, "2026-01-10T00:00:00Z", "Q-A")
    assert s["quote_sent_at"] == "2026-01-01T00:00:00Z"


def test_quote_sent_at_is_earliest_event_regardless_of_insertion_order(conn):
    insert_quote(conn, "Q-B", created_at="2026-01-10T00:00:00Z")
    # Insert the later event first to prove sorting is by timestamp, not row order.
    insert_event(conn, "e1", "quote_sent", "Q-B", "2026-01-02T00:00:00Z")
    insert_event(conn, "e2", "quote_sent", "Q-B", "2026-01-01T00:00:00Z")
    s = state_for(conn, "2026-01-20T00:00:00Z", "Q-B")
    assert s["quote_sent_at"] == "2026-01-01T00:00:00Z"


def test_closed_via_accepted_event_is_time_gated(conn):
    insert_quote(conn, "Q-C", created_at="2026-01-01T00:00:00Z")
    insert_event(conn, "e1", "quote_accepted", "Q-C", "2026-01-05T00:00:00Z")

    before = state_for(conn, "2026-01-03T00:00:00Z", "Q-C")
    after = state_for(conn, "2026-01-06T00:00:00Z", "Q-C")

    assert before["closed"] is False
    assert after["closed"] is True


def test_closed_via_dismissed_status_is_not_time_gated(conn):
    insert_quote(conn, "Q-D", created_at="2026-01-01T00:00:00Z", status="dismissed")
    s = state_for(conn, "2026-01-01T00:00:00Z", "Q-D")
    assert s["closed"] is True


def test_closed_via_accepted_status_with_no_accept_event(conn):
    # Mirrors Q-1017 in the real data: status is "accepted" but there is no
    # quote_accepted event to derive it from, so the status field itself
    # must close it, with no time-gating possible.
    insert_quote(conn, "Q-N", created_at="2026-01-01T00:00:00Z", status="accepted")
    s = state_for(conn, "2026-01-01T00:00:00Z", "Q-N")
    assert s["closed"] is True


def test_status_unknown_flag(conn):
    insert_quote(conn, "Q-Q1", created_at="2026-01-01T00:00:00Z", status="open")
    insert_quote(conn, "Q-Q2", created_at="2026-01-01T00:00:00Z", status="accepted")
    insert_quote(conn, "Q-Q3", created_at="2026-01-01T00:00:00Z", status="dismissed")
    insert_quote(conn, "Q-Q4", created_at="2026-01-01T00:00:00Z", status="expired")

    now_str = "2026-01-10T00:00:00Z"
    assert state_for(conn, now_str, "Q-Q1")["status_unknown"] is False
    assert state_for(conn, now_str, "Q-Q2")["status_unknown"] is False
    assert state_for(conn, now_str, "Q-Q3")["status_unknown"] is False
    assert state_for(conn, now_str, "Q-Q4")["status_unknown"] is True


def test_exact_tie_between_reply_and_outbound_message_leaves_customer_waiting(conn):
    insert_quote(conn, "Q-R", created_at="2026-01-01T00:00:00Z")
    tied_ts = "2026-01-02T00:00:00Z"
    # Row order deliberately has the reply inserted first; the tie-break
    # must still treat the reply as happening after the message.
    insert_event(conn, "e1", "customer_replied", "Q-R", tied_ts)
    insert_event(conn, "e2", "message_sent", "Q-R", tied_ts, direction="outbound")

    s = state_for(conn, "2026-01-10T00:00:00Z", "Q-R")
    assert s["customer_waiting"] is True
    assert s["follow_ups_sent"] == 1


def test_exact_tie_with_inbound_flagged_message_also_leaves_customer_waiting(conn):
    insert_quote(conn, "Q-S", created_at="2026-01-01T00:00:00Z")
    tied_ts = "2026-01-02T00:00:00Z"
    insert_event(conn, "e1", "message_sent", "Q-S", tied_ts, direction="inbound")
    insert_event(conn, "e2", "message_sent", "Q-S", tied_ts, direction="outbound")

    s = state_for(conn, "2026-01-10T00:00:00Z", "Q-S")
    assert s["customer_waiting"] is True
    assert s["follow_ups_sent"] == 1


def test_last_contact_is_later_of_outbound_message_and_field(conn):
    insert_quote(
        conn, "Q-E", created_at="2026-01-01T00:00:00Z", last_contact_at="2026-01-01T10:00:00Z"
    )
    insert_event(conn, "e1", "message_sent", "Q-E", "2026-01-05T10:00:00Z")  # no direction -> outbound
    s = state_for(conn, "2026-01-10T00:00:00Z", "Q-E")
    assert s["last_contact_at"] == "2026-01-05T10:00:00Z"


def test_last_contact_field_wins_when_more_recent_than_message(conn):
    insert_quote(
        conn, "Q-F", created_at="2026-01-01T00:00:00Z", last_contact_at="2026-01-09T00:00:00Z"
    )
    insert_event(conn, "e1", "message_sent", "Q-F", "2026-01-05T10:00:00Z")
    s = state_for(conn, "2026-01-10T00:00:00Z", "Q-F")
    assert s["last_contact_at"] == "2026-01-09T00:00:00Z"


def test_last_contact_field_in_the_future_is_ignored(conn):
    insert_quote(
        conn, "Q-G", created_at="2026-01-01T00:00:00Z", last_contact_at="2026-02-01T00:00:00Z"
    )
    s = state_for(conn, "2026-01-10T00:00:00Z", "Q-G")
    assert s["last_contact_at"] is None


def test_customer_waiting_and_follow_up_classification(conn):
    insert_quote(conn, "Q-H", created_at="2026-01-01T00:00:00Z")
    insert_event(conn, "e1", "customer_replied", "Q-H", "2026-01-02T00:00:00Z", channel="sms")
    # Answers the reply above -> counts as a reply, not a follow-up.
    insert_event(conn, "e2", "message_sent", "Q-H", "2026-01-03T00:00:00Z", direction="outbound")
    # No reply pending now -> this is a follow-up.
    insert_event(conn, "e3", "message_sent", "Q-H", "2026-01-04T00:00:00Z", direction="outbound")
    # New unanswered reply.
    insert_event(conn, "e4", "customer_replied", "Q-H", "2026-01-05T00:00:00Z", channel="sms")

    s = state_for(conn, "2026-01-06T00:00:00Z", "Q-H")
    assert s["customer_waiting"] is True
    assert s["follow_ups_sent"] == 1


def test_last_contact_at_counts_as_follow_up_unless_exact_match(conn):
    insert_quote(conn, "Q-I1", created_at="2026-01-01T00:00:00Z")
    insert_event(conn, "e1", "customer_replied", "Q-I1", "2026-01-02T00:00:00Z")
    insert_event(conn, "e2", "message_sent", "Q-I1", "2026-01-03T00:00:00Z")  # reply
    insert_event(conn, "e3", "message_sent", "Q-I1", "2026-01-04T00:00:00Z")  # follow-up #1

    # No last_contact_at field set -> only the one event-derived follow-up.
    s_no_field = state_for(conn, "2026-01-10T00:00:00Z", "Q-I1")
    assert s_no_field["follow_ups_sent"] == 1

    insert_quote(
        conn, "Q-I2", created_at="2026-01-01T00:00:00Z", last_contact_at="2026-01-04T00:00:00Z"
    )
    insert_event(conn, "e4", "customer_replied", "Q-I2", "2026-01-02T00:00:00Z")
    insert_event(conn, "e5", "message_sent", "Q-I2", "2026-01-03T00:00:00Z")
    insert_event(conn, "e6", "message_sent", "Q-I2", "2026-01-04T00:00:00Z")

    # last_contact_at exactly matches an outbound message -> not double counted.
    s_exact_match = state_for(conn, "2026-01-10T00:00:00Z", "Q-I2")
    assert s_exact_match["follow_ups_sent"] == 1

    insert_quote(
        conn, "Q-I3", created_at="2026-01-01T00:00:00Z", last_contact_at="2026-01-04T12:00:00Z"
    )
    insert_event(conn, "e7", "customer_replied", "Q-I3", "2026-01-02T00:00:00Z")
    insert_event(conn, "e8", "message_sent", "Q-I3", "2026-01-03T00:00:00Z")
    insert_event(conn, "e9", "message_sent", "Q-I3", "2026-01-04T00:00:00Z")

    # last_contact_at does not match any outbound message exactly -> extra follow-up.
    s_distinct = state_for(conn, "2026-01-10T00:00:00Z", "Q-I3")
    assert s_distinct["follow_ups_sent"] == 2


def test_views_since_last_contact_last_view_and_never_opened(conn):
    insert_quote(conn, "Q-J", created_at="2026-01-01T00:00:00Z")
    insert_event(conn, "e1", "message_sent", "Q-J", "2026-01-01T00:00:00Z")
    insert_event(conn, "e2", "quote_viewed", "Q-J", "2025-12-31T00:00:00Z")  # before contact
    insert_event(conn, "e3", "quote_viewed", "Q-J", "2026-01-02T00:00:00Z")  # after contact
    insert_event(conn, "e4", "quote_viewed", "Q-J", "2026-01-03T00:00:00Z")  # after contact, latest

    s = state_for(conn, "2026-01-10T00:00:00Z", "Q-J")
    assert s["views_since_last_contact"] == 2
    assert s["last_view_at"] == "2026-01-03T00:00:00Z"
    assert s["never_opened"] is False

    insert_quote(conn, "Q-K", created_at="2026-01-01T00:00:00Z")
    s_never = state_for(conn, "2026-01-10T00:00:00Z", "Q-K")
    assert s_never["never_opened"] is True
    assert s_never["last_view_at"] is None
    assert s_never["views_since_last_contact"] == 0


def test_phone_last_message_spans_quotes_with_same_phone(conn):
    insert_quote(conn, "Q-L1", created_at="2026-01-01T00:00:00Z", customer_phone="+1111")
    insert_quote(conn, "Q-L2", created_at="2026-01-01T00:00:00Z", customer_phone="+1111")
    insert_event(conn, "e1", "message_sent", "Q-L1", "2026-01-01T00:00:00Z")
    insert_event(conn, "e2", "customer_replied", "Q-L2", "2026-01-05T00:00:00Z")
    # After "now" below -- must not affect the result.
    insert_event(conn, "e3", "message_sent", "Q-L2", "2026-01-20T00:00:00Z")

    now_str = "2026-01-10T00:00:00Z"
    s1 = state_for(conn, now_str, "Q-L1")
    s2 = state_for(conn, now_str, "Q-L2")

    assert s1["phone_last_message_at"] == "2026-01-05T00:00:00Z"
    assert s2["phone_last_message_at"] == "2026-01-05T00:00:00Z"


def test_phone_last_message_includes_last_contact_at_with_no_events(conn):
    # Mirrors Q-1003/Q-1025 in the real data: they share a phone number,
    # Q-1003 has a last_contact_at field but no message/reply events, and
    # Q-1025 has neither events nor its own last_contact_at. The seed
    # contact on Q-1003 must still show up as the phone's cooldown anchor
    # for both quotes.
    insert_quote(
        conn, "Q-O1", created_at="2026-01-01T00:00:00Z",
        last_contact_at="2026-01-01T19:00:00Z", customer_phone="+2222",
    )
    insert_quote(conn, "Q-O2", created_at="2026-01-10T00:00:00Z", customer_phone="+2222")

    now_str = "2026-01-20T00:00:00Z"
    s1 = state_for(conn, now_str, "Q-O1")
    s2 = state_for(conn, now_str, "Q-O2")

    assert s1["phone_last_message_at"] == "2026-01-01T19:00:00Z"
    assert s2["phone_last_message_at"] == "2026-01-01T19:00:00Z"


def test_phone_last_message_ignores_last_contact_at_in_the_future(conn):
    insert_quote(
        conn, "Q-P1", created_at="2026-01-01T00:00:00Z",
        last_contact_at="2026-02-01T00:00:00Z", customer_phone="+3333",
    )
    s = state_for(conn, "2026-01-20T00:00:00Z", "Q-P1")
    assert s["phone_last_message_at"] is None


def test_events_out_of_insertion_order_are_sorted_by_timestamp(conn):
    insert_quote(conn, "Q-M", created_at="2026-01-01T00:00:00Z")
    # Insert a reply after its answering message in row order, but the
    # answering message's real timestamp is earlier -- order must follow
    # timestamps, not row insertion order.
    insert_event(conn, "e1", "message_sent", "Q-M", "2026-01-01T00:00:00Z")
    insert_event(conn, "e2", "customer_replied", "Q-M", "2026-01-02T00:00:00Z")

    s = state_for(conn, "2026-01-10T00:00:00Z", "Q-M")
    # The message at 01-01 predates the reply at 01-02, so it cannot have
    # answered it; the reply is still unanswered.
    assert s["customer_waiting"] is True
    assert s["follow_ups_sent"] == 1
