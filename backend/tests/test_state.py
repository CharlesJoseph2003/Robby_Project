from app.state import compute_all_quote_states, parse_ts
from tests.conftest import insert_event, insert_quote


def state_for(conn, now_str, quote_id):
    now = parse_ts(now_str)
    states = compute_all_quote_states(conn, now)
    return next(s for s in states if s["quote_id"] == quote_id)


def test_closed_via_accepted_event_is_time_gated(conn):
    insert_quote(conn, "Q-C", created_at="2026-01-01T00:00:00Z")
    insert_event(conn, "e1", "quote_accepted", "Q-C", "2026-01-05T00:00:00Z")

    before = state_for(conn, "2026-01-03T00:00:00Z", "Q-C")
    after = state_for(conn, "2026-01-06T00:00:00Z", "Q-C")

    assert before["closed"] is False
    assert after["closed"] is True


def test_closed_via_accepted_status_with_no_accept_event(conn):
    # Mirrors Q-1017 in the real data: status is "accepted" but there is no
    # quote_accepted event to derive it from, so the status field itself
    # must close it, with no time-gating possible.
    insert_quote(conn, "Q-N", created_at="2026-01-01T00:00:00Z", status="accepted")
    s = state_for(conn, "2026-01-01T00:00:00Z", "Q-N")
    assert s["closed"] is True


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
