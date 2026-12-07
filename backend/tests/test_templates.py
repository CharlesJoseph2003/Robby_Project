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
