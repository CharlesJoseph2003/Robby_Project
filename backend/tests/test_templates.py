import pytest

from app.policy import REASON_BIG_QUOTE_QUIET, REASON_NEVER_OPENED, REASON_VIEWED
from app.templates import build_message

ALL_NINE = [
    (REASON_VIEWED, 1, "Saw you had a look at the quote. Any questions I can answer?"),
    (
        REASON_VIEWED,
        2,
        "Looks like you're still weighing the quote. Happy to go over options or timing.",
    ),
    (REASON_VIEWED, 3, "One last check-in. If anything's holding you back, let me know."),
    (
        REASON_BIG_QUOTE_QUIET,
        1,
        "Just checking in on your quote. Happy to walk through anything.",
    ),
    (
        REASON_BIG_QUOTE_QUIET,
        2,
        "Wanted to follow up on the quote. Any questions on the work or timing?",
    ),
    (REASON_BIG_QUOTE_QUIET, 3, "Last note from me. If now's not the time, no problem."),
    (REASON_NEVER_OPENED, 1, "Making sure your quote came through: [QUOTE LINK]"),
    (REASON_NEVER_OPENED, 2, "Just bumping the quote in case it got buried: [QUOTE LINK]"),
    (
        REASON_NEVER_OPENED,
        3,
        "Last note from me on this one. The quote's here whenever you're ready: [QUOTE LINK]",
    ),
]


@pytest.mark.parametrize("reason_code,follow_up_number,body", ALL_NINE)
def test_all_nine_templates(reason_code, follow_up_number, body):
    message = build_message(reason_code, follow_up_number, "Jane Doe", "Sam")
    assert message == f"Hi Jane, it's Sam. {body}"


def test_never_opened_messages_include_the_quote_link():
    for follow_up_number in (1, 2, 3):
        message = build_message(REASON_NEVER_OPENED, follow_up_number, "Jane Doe", "Sam")
        assert "[QUOTE LINK]" in message


def test_viewed_and_big_quote_messages_have_no_quote_link():
    for reason_code in (REASON_VIEWED, REASON_BIG_QUOTE_QUIET):
        for follow_up_number in (1, 2, 3):
            message = build_message(reason_code, follow_up_number, "Jane Doe", "Sam")
            assert "[QUOTE LINK]" not in message


def test_every_message_starts_with_greeting_and_tech():
    for reason_code, follow_up_number, _ in ALL_NINE:
        message = build_message(reason_code, follow_up_number, "Jane Doe", "Sam")
        assert message.startswith("Hi Jane, it's Sam.")


def test_first_name_is_used_not_full_name():
    message = build_message(REASON_VIEWED, 1, "Bill Boone", "Zach")
    assert message.startswith("Hi Bill, it's Zach.")
    assert "Boone" not in message


def test_matches_prd_example_bill_boone_never_opened_follow_up_1():
    message = build_message(REASON_NEVER_OPENED, 1, "Bill Boone", "Zach")
    assert message == "Hi Bill, it's Zach. Making sure your quote came through: [QUOTE LINK]"


def test_matches_prd_example_carl_dawson_viewed_follow_up_2():
    message = build_message(REASON_VIEWED, 2, "Carl Dawson", "Jaden")
    assert (
        message
        == "Hi Carl, it's Jaden. Looks like you're still weighing the quote. "
        "Happy to go over options or timing."
    )


def test_single_word_customer_name_is_used_as_is():
    message = build_message(REASON_VIEWED, 1, "Cher", "Zach")
    assert message.startswith("Hi Cher, it's Zach.")


def test_unknown_reason_code_raises():
    with pytest.raises(ValueError):
        build_message("not_a_real_reason", 1, "Jane Doe", "Sam")


def test_unknown_follow_up_number_raises():
    with pytest.raises(ValueError):
        build_message(REASON_VIEWED, 4, "Jane Doe", "Sam")
