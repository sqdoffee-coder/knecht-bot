"""Test-Helfer: Zeiten und Fahrten."""

from __future__ import annotations

from datetime import datetime

from pendler.models import BERLIN, Leg, StopTime

DAY = "2026-12-18"


def dt(when: str) -> datetime:
    """'2026-12-21 07:03' → aware datetime in Europe/Berlin."""
    return datetime.fromisoformat(when).replace(tzinfo=BERLIN)


def at(time_s: str) -> datetime:
    """'06:41' → aware datetime am Testtag (DAY)."""
    return dt(f"{DAY} {time_s}")


def ride(line: str, dep: str, arr: str, a: str = "A", b: str = "B", walk: int = 0) -> Leg:
    return Leg(line, a, f"id-{a}", b, f"id-{b}", StopTime(at(dep), None), StopTime(at(arr), None), f"{line}-{dep}", walk)
