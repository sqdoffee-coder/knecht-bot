"""Тесты логики недели."""

from datetime import date

from pendler.domain.week import copy_week, planning_monday
from pendler.models import DayPlan


def test_copy_week():
    prev = {date(2026, 3, 24): DayPlan(date(2026, 3, 24), True), date(2026, 3, 27): DayPlan(date(2026, 3, 27), False)}
    assert copy_week(prev, date(2026, 3, 30)) == {date(2026, 3, 31): DayPlan(date(2026, 3, 31), True),
                                                  date(2026, 4, 3): DayPlan(date(2026, 4, 3), False)}


def test_planning_monday():
    assert planning_monday(date(2026, 12, 18)) == date(2026, 12, 14)  # пт
    assert planning_monday(date(2026, 12, 19)) == date(2026, 12, 21)  # сб
