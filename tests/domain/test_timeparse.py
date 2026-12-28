from datetime import time

import pytest

from pendler.domain.timeparse import parse_time_text


@pytest.mark.parametrize(
    "text,expected",
    [
        ("17:30", time(17, 30)),
        ("1730", time(17, 30)),
        ("17.30", time(17, 30)),
        ("7:05", time(7, 5)),
        (" 9:00 ", time(9, 0)),
        ("730", time(7, 30)),
        ("7:5", None),
        ("25:00", None),
        ("17:60", None),
        ("привет", None),
        ("", None),
    ],
)
def test_parse_time_text(text, expected):
    assert parse_time_text(text) == expected