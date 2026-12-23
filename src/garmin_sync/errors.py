"""Failures that are explained to the person asking."""

from enum import StrEnum


class NextStep(StrEnum):
    """What the assistant should do about a failure, in words it can act on."""

    RETRY_LATER = "Try again later; an immediate retry is unlikely to help."
    FIX_REQUEST = "Change the request and try again."
    ASK_USER = "Tell the user; only they can fix this."
    REPORT_BUG = "This is a bug in the garmin-sync server. Tell the user, and do not retry."


class Problem(Exception):
    """An anticipated failure. The message is safe and useful to show."""

    def __init__(self, message: str, next_step: NextStep) -> None:
        super().__init__(message)
        self.next_step = next_step
