"""Разбор термина одной строкой: '14.01 15:30 Зубной'."""

import re
from datetime import datetime

from pendler.models import BERLIN

_RE = re.compile(r"^\s*(\d{1,2})\.(\d{1,2})(?:\.(\d{4}|\d{2})?)?\s+(\d{1,2})[:.](\d{2})\s+(\S.*?)\s*$", re.S)


def parse_termin(text: str, now: datetime) -> tuple[datetime, str] | None:
    """Без года: ближайшая такая дата. Не похоже на термин или даты не бывает → None."""
    m = _RE.match(text)
    if m is None:
        return None
    day, month, year, hour, minute = (int(x) if x else None for x in m.groups()[:5])
    try:
        at = datetime(year % 100 + 2000 if year else now.year, month, day, hour, minute, tzinfo=BERLIN)
        if not year and at < now:
            at = at.replace(year=at.year + 1)
    except ValueError:
        return None
    return at, m[6][:200]
