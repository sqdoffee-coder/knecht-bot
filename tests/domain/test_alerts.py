"""Task 5: решение «писать или нет» — алерты из последовательности снимков."""

from pendler.domain.alerts import (
    AlertKind,
    Snapshot,
    decide,
)

CANCELLED = AlertKind.CANCELLED
DELAY = AlertKind.DELAY
TRANSFER_BROKEN = AlertKind.TRANSFER_BROKEN
MISSING = AlertKind.MISSING
BACK_TO_NORMAL = AlertKind.BACK_TO_NORMAL


def ok(found=True, cancelled=False, delay=0, transfer_ok=True):
    return Snapshot(found, cancelled, delay, transfer_ok)


def run(seq):  # прогоняет снимки, возвращает алерты по шагам
    state, out = None, []
    for s in seq:
        a, state = decide(state, s); out.append(a)
    return out


def test_quiet_when_ok():
    assert run([ok(), ok(delay=2), ok(delay=4)]) == [[], [], []]


def test_delay_hysteresis():
    assert run([ok(delay=6), ok(delay=7), ok(delay=9)]) == [[DELAY], [], [DELAY]]


def test_cancel_once():
    assert run([ok(), ok(cancelled=True), ok(cancelled=True)]) == [[], [CANCELLED], []]


def test_transfer_broken_then_back():
    assert run([ok(), ok(transfer_ok=False), ok()]) == [[], [TRANSFER_BROKEN], [BACK_TO_NORMAL]]


def test_missing_once():
    assert run([ok(), ok(found=False), ok(found=False)]) == [[], [MISSING], []]


def test_no_realtime_no_alert():
    assert run([ok(delay=None), ok(delay=None)]) == [[], []]


def test_first_snapshot_problem():
    assert run([ok(delay=8)]) == [[DELAY]]


def test_back_to_normal_after_delay():
    assert run([ok(delay=8), ok(delay=2)]) == [[DELAY], [BACK_TO_NORMAL]]
