"""
Saying no: an exception whose message is meant for people.
"""


class Refused(ValueError):
    """Something that can't be done. The message is meant for people."""


def whole(text: str) -> bool:
    """Whether it can be sent and saved. Half an emoji can't."""
    try:
        text.encode()
    except UnicodeEncodeError:
        return False
    return True
