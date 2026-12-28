"""Task 5: решение «писать или нет» — чистая логика алертов (спека 7.3)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class AlertKind(Enum):
    CANCELLED = "cancelled"
    DELAY = "delay"
    TRANSFER_BROKEN = "transfer_broken"
    MISSING = "missing"
    BACK_TO_NORMAL = "back_to_normal"


@dataclass(frozen=True)
class Snapshot:
    """Один снимок состояния соединения на момент опроса."""

    found: bool
    cancelled: bool
    delay_min: int | None
    transfer_ok: bool


@dataclass(frozen=True)
class TrackState:
    """То, что бот помнит между опросами (хранится вместе с соединением)."""

    cancelled: bool
    notified_delay: int
    transfer_ok: bool
    missing: bool
    problem: bool


def decide(
    prev: TrackState | None,
    snap: Snapshot,
    threshold: int = 5,
    hysteresis: int = 3,
) -> tuple[list[AlertKind], TrackState]:
    """Сравнивает снимок с прошлым состоянием и решает, о чём писать.

    Правила (спека 7.3): отмена — один раз; задержка ≥ threshold и
    |delay − notified_delay| ≥ hysteresis → DELAY; transfer_ok стал False → TRANSFER_BROKEN; found=False → MISSING один раз;
    если был problem и теперь чисто → BACK_TO_NORMAL. delay_min=None никогда
    не даёт DELAY.
    """
    alerts: list[AlertKind] = []

    # Задержка «активна» только при реальном опоздании найденного поезда.
    delay_active = (
        snap.found
        and not snap.cancelled
        and snap.delay_min is not None
        and snap.delay_min >= threshold
    )

    if snap.cancelled and (prev is None or not prev.cancelled):
        alerts.append(AlertKind.CANCELLED)

    if delay_active and (prev is None or abs(snap.delay_min - prev.notified_delay) >= hysteresis):
        alerts.append(AlertKind.DELAY)

    if not snap.transfer_ok and (prev is None or prev.transfer_ok):
        alerts.append(AlertKind.TRANSFER_BROKEN)

    if not snap.found and (prev is None or not prev.missing):
        alerts.append(AlertKind.MISSING)

    problem = snap.cancelled or not snap.found or delay_active or not snap.transfer_ok
    if prev is not None and prev.problem and not problem:
        alerts.append(AlertKind.BACK_TO_NORMAL)

    # notified_delay обновляется только когда реально отправили DELAY;
    # внутри эпизода держим прошлое значение (иначе гистерезис не работает),
    # вне эпизода сбрасываем в 0 (новая задержка = новое уведомление).
    if AlertKind.DELAY in alerts:
        notified_delay = snap.delay_min
    elif delay_active and prev is not None:
        notified_delay = prev.notified_delay
    else:
        notified_delay = 0

    state = TrackState(
        cancelled=snap.cancelled,
        notified_delay=notified_delay,
        transfer_ok=snap.transfer_ok,
        missing=not snap.found,
        problem=problem,
    )
    return alerts, state