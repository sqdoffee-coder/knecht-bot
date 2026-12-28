"""Что не так с соединением: сравнение плана с живыми данными."""

from datetime import datetime, timedelta

from pendler.domain.alerts import Snapshot
from pendler.models import Leg


def assess(legs: list[Leg], fresh: list[Leg | None], now: datetime) -> tuple[Snapshot, int | None]:
    """Снимок и номер первой поездки, на которую не сесть. fresh[i] is None — рейс исчез из расписания."""
    seen = [f or leg for f, leg in zip(fresh, legs, strict=True)]
    ahead = [i for i, leg in enumerate(seen) if leg.dep.effective >= now]
    missing = [i for i in ahead if fresh[i] is None]
    cancelled = [i for i in ahead if seen[i].cancelled]
    broken = [i for i in ahead if i and seen[i - 1].arr.effective + timedelta(minutes=seen[i].walk_min)
              > seen[i].dep.effective]
    delay = max(t.delay_min or 0 for t in [*(seen[i].dep for i in ahead), seen[-1].arr])
    return (Snapshot(not missing, bool(cancelled), delay, not broken),
            min(missing + cancelled + broken, default=None))
