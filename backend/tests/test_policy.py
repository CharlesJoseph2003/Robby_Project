from app.policy import evaluate_quotes
from app.state import parse_ts
from tests.conftest import insert_event, insert_quote


def run(conn, now_str):
    return evaluate_quotes(conn, parse_ts(now_str))


def follow_up_for(result, quote_id):
    return next((f for f in result["follow_ups"] if f["quote_id"] == quote_id), None)


def not_eligible_for(result, quote_id):
    return next((i for i in result["not_eligible"] if i["quote_id"] == quote_id), None)


def needs_a_person_for(result, quote_id):
    return next((i for i in result["needs_a_person"] if i["quote_id"] == quote_id), None)


def test_closed_quote_is_not_eligible(conn):
    insert_quote(conn, "Q-1", created_at="2026-01-01T00:00:00Z", status="accepted")
    result = run(conn, "2026-01-10T00:00:00Z")
    assert not_eligible_for(result, "Q-1")["not_eligible_reason"] == "closed status"
    assert follow_up_for(result, "Q-1") is None


def test_customer_waiting_goes_to_needs_a_person(conn):
    insert_quote(conn, "Q-4", created_at="2026-01-01T00:00:00Z")
    insert_event(conn, "e1", "customer_replied", "Q-4", "2026-01-05T00:00:00Z")
    result = run(conn, "2026-01-10T00:00:00Z")
    assert needs_a_person_for(result, "Q-4")["waiting_since"] == "2026-01-05T00:00:00Z"
    assert not_eligible_for(result, "Q-4") is None
    assert follow_up_for(result, "Q-4") is None


def test_reply_after_quote_closed_goes_to_needs_a_person_marked_quote_closed(conn):
    insert_quote(conn, "Q-NP5", created_at="2026-01-01T00:00:00Z")
    insert_event(conn, "e1", "quote_accepted", "Q-NP5", "2026-01-05T00:00:00Z")
    insert_event(conn, "e2", "customer_replied", "Q-NP5", "2026-01-06T00:00:00Z")
    result = run(conn, "2026-01-10T00:00:00Z")

    entry = needs_a_person_for(result, "Q-NP5")
    assert entry is not None
    assert entry["note"] == "quote closed"
    assert entry["waiting_since"] == "2026-01-06T00:00:00Z"
    assert not_eligible_for(result, "Q-NP5") is None
    assert follow_up_for(result, "Q-NP5") is None


def test_contacted_within_48_hours_is_ineligible(conn):
    insert_quote(
        conn, "Q-5", created_at="2026-01-01T00:00:00Z",
        last_contact_at="2026-01-09T06:00:00Z", customer_phone="+5",
    )
    insert_event(conn, "e1", "quote_viewed", "Q-5", "2026-01-09T12:00:00Z")
    # now - last_contact = 1 day, inside the 48h cooldown.
    result = run(conn, "2026-01-10T06:00:00Z")
    assert not_eligible_for(result, "Q-5")["not_eligible_reason"] == "contacted in the last 48 hours"


def test_three_follow_ups_already_sent_is_ineligible(conn):
    insert_quote(conn, "Q-6", created_at="2026-01-01T00:00:00Z")
    insert_event(conn, "e1", "message_sent", "Q-6", "2026-01-02T00:00:00Z")
    insert_event(conn, "e2", "message_sent", "Q-6", "2026-01-04T00:00:00Z")
    insert_event(conn, "e3", "message_sent", "Q-6", "2026-01-06T00:00:00Z")
    insert_event(conn, "e4", "quote_viewed", "Q-6", "2026-01-09T00:00:00Z")
    result = run(conn, "2026-01-10T00:00:00Z")
    assert not_eligible_for(result, "Q-6")["not_eligible_reason"] == "3 follow ups sent"


def test_only_top_ranked_quote_per_phone_is_drafted(conn):
    insert_quote(
        conn, "Q-13-small", created_at="2026-01-01T00:00:00Z", amount=1000, customer_phone="+1"
    )
    insert_quote(
        conn, "Q-13-big", created_at="2026-01-01T00:00:00Z", amount=20000, customer_phone="+1"
    )
    result = run(conn, "2026-01-10T00:00:00Z")

    assert follow_up_for(result, "Q-13-big") is not None
    assert follow_up_for(result, "Q-13-small") is None
    assert (
        not_eligible_for(result, "Q-13-small")["not_eligible_reason"]
        == "another quote for this customer goes first"
    )
