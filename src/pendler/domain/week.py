"""Логика недели: начало недели, копия недели."""

from __future__ import annotations

from datetime import date, timedelta

from pendler.models import DayPlan


def week_monday(d: date) -> date:
    """Понедельник недели, содержащей d."""
    return d - timedelta(days=d.weekday())


def planning_monday(today: date) -> date:
    """Неделя, которую сейчас планируют: в выходные уже следующая."""
    return week_monday(today + timedelta(days=2))


def copy_week(prev: dict[date, DayPlan], target_monday: date) -> dict[date, DayPlan]:
    """Те же дни недели, начиная с target_monday."""
    days = {target_monday + timedelta(days=d.weekday()): p.office for d, p in prev.items()}
    return {d: DayPlan(d, office) for d, office in days.items()}
