"""Freitext-Uhrzeiten parsen: '17:30', '1730', '17.30' → time oder None."""

import re
from datetime import time

_TIME_RE = re.compile(r"^\s*(\d{1,2})[:.]?(\d{2})\s*$")


def parse_time_text(text: str) -> time | None:
    """'17:30'/'1730'/'17.30' → time(17, 30); ungültige Eingabe → None."""
    match = _TIME_RE.match(text)
    if match is None:
        return None
    hours, minutes = int(match.group(1)), int(match.group(2))
    if not (0 <= hours <= 23 and 0 <= minutes <= 59):
        return None
    return time(hours, minutes)