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


# --- Each condition, failing in turn -----------------------------------


def test_closed_quote_is_not_eligible(conn):
    insert_quote(conn, "Q-1", created_at="2026-01-01T00:00:00Z", status="accepted")
    result = run(conn, "2026-01-10T00:00:00Z")
    assert not_eligible_for(result, "Q-1")["not_eligible_reason"] == "closed status"
    assert follow_up_for(result, "Q-1") is None


def test_unknown_status_is_not_eligible(conn):
    insert_quote(conn, "Q-2", created_at="2026-01-01T00:00:00Z", status="expired")
    result = run(conn, "2026-01-10T00:00:00Z")
    assert not_eligible_for(result, "Q-2")["not_eligible_reason"] == "unknown status"


def test_not_created_yet_is_not_eligible(conn):
    insert_quote(conn, "Q-3", created_at="2026-02-01T00:00:00Z")
    result = run(conn, "2026-01-10T00:00:00Z")
    assert not_eligible_for(result, "Q-3")["not_eligible_reason"] == "not created yet"


def test_customer_waiting_goes_to_needs_a_person(conn):
    insert_quote(conn, "Q-4", created_at="2026-01-01T00:00:00Z")
    insert_event(conn, "e1", "customer_replied", "Q-4", "2026-01-05T00:00:00Z")
    result = run(conn, "2026-01-10T00:00:00Z")
    assert needs_a_person_for(result, "Q-4")["waiting_since"] == "2026-01-05T00:00:00Z"
    assert not_eligible_for(result, "Q-4") is None
    assert follow_up_for(result, "Q-4") is None


def test_needs_a_person_sorted_longest_waiting_first(conn):
    insert_quote(conn, "Q-NP1", created_at="2026-01-01T00:00:00Z")
    insert_event(conn, "e1", "customer_replied", "Q-NP1", "2026-01-05T00:00:00Z")
    insert_quote(conn, "Q-NP2", created_at="2026-01-01T00:00:00Z")
    insert_event(conn, "e2", "customer_replied", "Q-NP2", "2026-01-02T00:00:00Z")

    result = run(conn, "2026-01-10T00:00:00Z")
    ids = [p["quote_id"] for p in result["needs_a_person"]]
    assert ids.index("Q-NP2") < ids.index("Q-NP1")  # Jan 2 waited longer than Jan 5


def test_closed_via_status_only_with_unanswered_reply_stays_not_eligible(conn):
    # status="accepted" with no quote_accepted event -> no closed_at to
    # compare the reply against, so it defaults to not eligible rather
    # than needs_a_person.
    insert_quote(conn, "Q-NP3", created_at="2026-01-01T00:00:00Z", status="accepted")
    insert_event(conn, "e1", "customer_replied", "Q-NP3", "2026-01-05T00:00:00Z")
    result = run(conn, "2026-01-10T00:00:00Z")
    assert not_eligible_for(result, "Q-NP3")["not_eligible_reason"] == "closed status"
    assert needs_a_person_for(result, "Q-NP3") is None


def test_reply_before_quote_closed_stays_not_eligible(conn):
    insert_quote(conn, "Q-NP4", created_at="2026-01-01T00:00:00Z")
    insert_event(conn, "e1", "customer_replied", "Q-NP4", "2026-01-02T00:00:00Z")
    insert_event(conn, "e2", "quote_accepted", "Q-NP4", "2026-01-05T00:00:00Z")
    result = run(conn, "2026-01-10T00:00:00Z")
    assert not_eligible_for(result, "Q-NP4")["not_eligible_reason"] == "closed status"
    assert needs_a_person_for(result, "Q-NP4") is None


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


def test_ordinary_needs_a_person_entries_have_no_note(conn):
    insert_quote(conn, "Q-NP6", created_at="2026-01-01T00:00:00Z")
    insert_event(conn, "e1", "customer_replied", "Q-NP6", "2026-01-05T00:00:00Z")
    result = run(conn, "2026-01-10T00:00:00Z")
    assert needs_a_person_for(result, "Q-NP6")["note"] is None


def test_contacted_within_48_hours_is_ineligible(conn):
    insert_quote(
        conn, "Q-5", created_at="2026-01-01T00:00:00Z",
        last_contact_at="2026-01-09T06:00:00Z", customer_phone="+5",
    )
    insert_event(conn, "e1", "quote_viewed", "Q-5", "2026-01-09T12:00:00Z")
    # now - last_contact = 1 day, inside the 48h cooldown.
    result = run(conn, "2026-01-10T06:00:00Z")
    assert not_eligible_for(result, "Q-5")["not_eligible_reason"] == "contacted in the last 48 hours"


def test_exactly_48_hours_passes_the_cooldown(conn):
    insert_quote(
        conn, "Q-5B", created_at="2026-01-01T00:00:00Z",
        last_contact_at="2026-01-08T06:00:00Z", customer_phone="+5b",
    )
    insert_event(conn, "e1", "quote_viewed", "Q-5B", "2026-01-08T12:00:00Z")
    result = run(conn, "2026-01-10T06:00:00Z")  # exactly 48h since last_contact_at
    assert follow_up_for(result, "Q-5B") is not None


def test_three_follow_ups_already_sent_is_ineligible(conn):
    insert_quote(conn, "Q-6", created_at="2026-01-01T00:00:00Z")
    insert_event(conn, "e1", "message_sent", "Q-6", "2026-01-02T00:00:00Z")
    insert_event(conn, "e2", "message_sent", "Q-6", "2026-01-04T00:00:00Z")
    insert_event(conn, "e3", "message_sent", "Q-6", "2026-01-06T00:00:00Z")
    insert_event(conn, "e4", "quote_viewed", "Q-6", "2026-01-09T00:00:00Z")
    result = run(conn, "2026-01-10T00:00:00Z")
    assert not_eligible_for(result, "Q-6")["not_eligible_reason"] == "3 follow ups sent"


def test_no_reason_today_is_ineligible(conn):
    # Viewed once in the past (so not never_opened), nothing since, small amount.
    insert_quote(conn, "Q-7", created_at="2026-01-01T00:00:00Z", amount=1000)
    insert_event(conn, "e1", "message_sent", "Q-7", "2026-01-05T00:00:00Z")
    insert_event(conn, "e2", "quote_viewed", "Q-7", "2026-01-02T00:00:00Z")  # before contact
    result = run(conn, "2026-01-10T00:00:00Z")
    assert not_eligible_for(result, "Q-7")["not_eligible_reason"] == "no reason today"


# --- Reasons, and priority order between them ---------------------------


def test_reason_viewed(conn):
    insert_quote(conn, "Q-8", created_at="2026-01-01T00:00:00Z", amount=1000)
    insert_event(conn, "e1", "message_sent", "Q-8", "2026-01-05T18:00:00Z")
    insert_event(conn, "e2", "quote_viewed", "Q-8", "2026-01-06T18:00:00Z")
    result = run(conn, "2026-01-10T00:00:00Z")
    f = follow_up_for(result, "Q-8")
    assert f["reason_code"] == "viewed"
    assert f["reason"] == "Viewed 1 time since we last reached out on Jan 5"


def test_reason_big_quote_gone_quiet(conn):
    insert_quote(conn, "Q-9", created_at="2026-01-01T00:00:00Z", amount=18000)
    # Viewed once, before contact -> not never_opened, but no views since
    # contact either, so it falls through past "viewed" and "never opened"
    # to the big-quote-quiet check.
    insert_event(conn, "e1", "quote_viewed", "Q-9", "2026-01-01T18:00:00Z")
    insert_event(conn, "e2", "message_sent", "Q-9", "2026-01-03T18:00:00Z")
    result = run(conn, "2026-01-10T18:00:00Z")  # 7 days since last contact
    f = follow_up_for(result, "Q-9")
    assert f["reason_code"] == "big_quote_gone_quiet"
    assert f["reason"] == "$18,000 quote, no contact in 7 days"


def test_reason_never_opened(conn):
    insert_quote(conn, "Q-10", created_at="2026-08-02T18:00:00Z", amount=1000)
    result = run(conn, "2026-08-03T18:00:00Z")
    f = follow_up_for(result, "Q-10")
    assert f["reason_code"] == "never_opened"
    assert f["reason"] == "Never opened since it was sent on Aug 2"


def test_reason_date_is_shown_in_america_new_york_time(conn):
    # Midnight UTC on Aug 2 is 8pm the previous evening in New York (EDT,
    # UTC-4 in August) -> the displayed date must roll back to Aug 1.
    insert_quote(conn, "Q-TZ", created_at="2026-08-02T00:00:00Z", amount=1000)
    result = run(conn, "2026-08-03T00:00:00Z")
    f = follow_up_for(result, "Q-TZ")
    assert f["reason_code"] == "never_opened"
    assert f["reason"] == "Never opened since it was sent on Aug 1"


def test_viewed_takes_priority_over_never_opened_and_big_quote(conn):
    insert_quote(conn, "Q-11", created_at="2026-01-01T00:00:00Z", amount=18000)
    insert_event(conn, "e1", "message_sent", "Q-11", "2026-01-03T18:00:00Z")
    insert_event(conn, "e2", "quote_viewed", "Q-11", "2026-01-09T18:00:00Z")
    result = run(conn, "2026-01-10T00:00:00Z")
    assert follow_up_for(result, "Q-11")["reason_code"] == "viewed"


def test_never_opened_takes_priority_over_big_quote_gone_quiet(conn):
    insert_quote(conn, "Q-12", created_at="2026-01-01T00:00:00Z", amount=18000)
    # Never viewed, never contacted, and quiet well past the big-quote
    # threshold -- never_opened must still win now that it's checked
    # before big_quote_gone_quiet.
    result = run(conn, "2026-01-10T00:00:00Z")
    assert follow_up_for(result, "Q-12")["reason_code"] == "never_opened"


# --- Ranking / top-per-phone --------------------------------------------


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


def test_ranking_tie_break_by_views_then_quote_sent_at(conn):
    insert_quote(
        conn, "Q-1003-like", created_at="2026-08-01T15:00:00Z", amount=850, customer_phone="+9"
    )
    insert_quote(
        conn, "Q-1025-like", created_at="2026-08-10T12:00:00Z", amount=850, customer_phone="+9"
    )
    result = run(conn, "2026-08-16T00:00:00Z")

    # Same amount, same (zero) views -> earliest quote_sent_at wins.
    assert follow_up_for(result, "Q-1003-like") is not None
    assert follow_up_for(result, "Q-1025-like") is None
    assert (
        not_eligible_for(result, "Q-1025-like")["not_eligible_reason"]
        == "another quote for this customer goes first"
    )


def test_follow_ups_list_is_sorted_by_rank(conn):
    insert_quote(conn, "Q-small", created_at="2026-01-01T00:00:00Z", amount=1000, customer_phone="+a")
    insert_quote(conn, "Q-big", created_at="2026-01-01T00:00:00Z", amount=20000, customer_phone="+b")
    result = run(conn, "2026-01-10T00:00:00Z")

    ids = [f["quote_id"] for f in result["follow_ups"]]
    assert ids.index("Q-big") < ids.index("Q-small")


# --- Output shape --------------------------------------------------------


def test_follow_up_entry_has_the_requested_fields(conn):
    insert_quote(
        conn,
        "Q-14",
        created_at="2026-01-01T00:00:00Z",
        amount=1500,
        customer_phone="+15551234",
        customer_name="Jane Doe",
        tech_name="Ridge",
    )
    insert_event(conn, "e1", "message_sent", "Q-14", "2026-01-05T00:00:00Z")
    insert_event(conn, "e2", "quote_viewed", "Q-14", "2026-01-06T00:00:00Z")
    result = run(conn, "2026-01-10T00:00:00Z")
    f = follow_up_for(result, "Q-14")

    assert f["quote_id"] == "Q-14"
    assert f["customer_name"] == "Jane Doe"
    assert f["customer_phone"] == "+15551234"
    assert f["tech_name"] == "Ridge"
    assert f["amount"] == 1500
    assert isinstance(f["reason"], str) and f["reason"]


def test_amount_is_shown_as_whole_dollars(conn):
    insert_quote(conn, "Q-15", created_at="2026-01-01T00:00:00Z", amount=1234.6)
    result = run(conn, "2026-01-10T00:00:00Z")
    f = follow_up_for(result, "Q-15")
    assert f["amount"] == 1235
    assert isinstance(f["amount"], int)
