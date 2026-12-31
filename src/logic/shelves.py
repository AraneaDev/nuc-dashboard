"""
A folder with music as the settings write it down: a name, and then its path.
"""

import re

MOST_SHELVES = 6


def shelf_line(shelf: tuple[str, str]) -> str:
    """The way the config has it."""
    return " ".join(shelf)


def parse_shelf(line: str) -> tuple[str, str] | None:
    """Its name and path; None for a line that isn't right."""
    found = re.fullmatch(r"\s*([^/]{1,30}?)\s+(/.*?)/*\s*", line)
    return (found.group(1), found.group(2) or "/") if found and found.group(2).strip("/") else None
