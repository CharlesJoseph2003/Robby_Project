"""Message templates for drafted follow-ups (Robby Follow-Up Rules PRD).

One template per (reason, follow-up number) -- 3 reasons x 3 follow-ups
= 9 messages. Every message starts "Hi [first name], it's [tech]."
Never-opened messages include [QUOTE LINK].
"""

from app.policy import REASON_BIG_QUOTE_QUIET, REASON_NEVER_OPENED, REASON_VIEWED

_TEMPLATES = {
    REASON_VIEWED: {
        1: "Saw you had a look at the quote. Any questions I can answer?",
        2: "Looks like you're still weighing the quote. Happy to go over options or timing.",
        3: "One last check-in. If anything's holding you back, let me know.",
    },
    REASON_BIG_QUOTE_QUIET: {
        1: "Just checking in on your quote. Happy to walk through anything.",
        2: "Wanted to follow up on the quote. Any questions on the work or timing?",
        3: "Last note from me. If now's not the time, no problem.",
    },
    REASON_NEVER_OPENED: {
        1: "Making sure your quote came through: [QUOTE LINK]",
        2: "Just bumping the quote in case it got buried: [QUOTE LINK]",
        3: "Last note from me on this one. The quote's here whenever you're ready: [QUOTE LINK]",
    },
}


def _first_name(customer_name: str) -> str:
    return (customer_name or "").strip().split(" ")[0]


def build_message(reason_code: str, follow_up_number: int, customer_name: str, tech_name: str) -> str:
    try:
        body = _TEMPLATES[reason_code][follow_up_number]
    except KeyError as exc:
        raise ValueError(
            f"No template for reason={reason_code!r}, follow_up_number={follow_up_number!r}"
        ) from exc

    return f"Hi {_first_name(customer_name)}, it's {tech_name}. {body}"
