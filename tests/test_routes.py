"""Маршруты: соединение дня, слежка, замена, ввод в чате, клиент Transitous."""

import json
import re
from dataclasses import asdict
from datetime import date, time, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import aiohttp
import pytest

from builders import at, dt, ride
from conftest import D
from pendler.models import DayPlan, Leg, Route
from pendler.providers.transitous import TransitousClient, TransitousError
from pendler.scheduler import Jobs
from pendler.texts import ROUTE_LOST, ROUTES_DOWN, format_summary
from test_handlers import RouterEnv

BUS = ride("Bus 1", "06:32", "06:50", "A", "X")
TRAIN = ride("RB1", "06:57", "07:20", "X", "B", walk=5)
LATER = ride("RB2", "07:27", "07:50", "X", "B", walk=5)
WHOLE_LATER = [ride("Bus 1", "07:02", "07:20", "A", "X"), LATER]


@pytest.fixture
def j(env):
    e = SimpleNamespace(now=at("05:45"), sent=[], repo=env.repo, transit=env.transit, svc=env.svc)

    async def send(m):
        e.sent.append(m.text)
    e.jobs = Jobs(env.svc, env.repo, send, clock=lambda: e.now)
    env.transit.plans = [[BUS, TRAIN], WHOLE_LATER, [LATER]]
    env.repo.add_route("id-A", "A", "id-B", "B", time(6, 30), "4")  # пятница

    async def tick(t):
        e.now = at(t)
        n = len(e.sent)
        await e.jobs.routes()
        return e.sent[n:]
    e.tick = tick
    return e


async def test_quiet_when_on_time_and_light_on_the_service(j):
    for t in ("05:00", "05:05", "05:35", "06:40", "06:57", "07:05", "12:00"):
        assert await j.tick(t) == []
    kinds = [c[0] for c in j.transit.calls]
    assert kinds.count("plan") == 1 and kinds.count("refresh") == 6  # только в окне 05:30–06:57


async def test_late_earlier_train_is_not_picked(j):
    early = ride("RB0", "06:27", "07:00")
    j.transit.delay(early, 5, 5)
    j.transit.plans.insert(0, [j.transit.live[early.trip_id]])
    assert "Bus 1 06:32" in format_summary(await j.svc.summary(D))


async def test_delay_told_once_then_shrinks(j):
    await j.tick("05:35")
    j.transit.delay(TRAIN, 12, 12)
    (msg,) = await j.tick("05:40")
    assert "A → B, 06:30" in msg and "Опоздание 12 мин, прибытие около 07:32" in msg and "Замена" not in msg
    assert await j.tick("05:45") == []
    j.transit.delay(TRAIN, 3, 3)
    assert "сократилось" in (await j.tick("05:50"))[0]


async def test_delay_below_threshold_is_quiet(j):
    j.transit.delay(TRAIN, 9, 9)
    assert await j.tick("05:40") == []


async def test_cancel_offers_replacement_and_watches_it(j):
    await j.tick("05:35")
    j.transit.cancel(BUS)
    (msg,) = await j.tick("05:40")
    assert "Отменён Bus 1 06:32 (A)" in msg and "Замена: Bus 1 07:02 → RB2 07:27, прибытие 07:50" in msg
    assert await j.tick("05:45") == []
    j.transit.cancel(LATER)
    (msg,) = await j.tick("07:10")  # за пределами старого окна: следим уже за заменой
    assert "Отменён RB2 07:27" in msg and "Замену не нашёл" in msg
    assert await j.tick("07:30") == []  # и не «всё снова по плану»


async def test_broken_transfer_replaced_from_transfer_stop(j):
    await j.tick("06:30")
    j.transit.delay(BUS, 4, 4)  # 06:54 + 5 мин пешком > 06:57
    (msg,) = await j.tick("06:40")
    assert "Не успеваешь пересесть на RB1 06:57 (X)" in msg and "Замена: пешком 5 мин до X, RB2 07:27" in msg
    assert j.transit.calls[-1][:3] == ("plan", "id-X", "id-B")
    assert await j.tick("06:45") == []


async def test_train_waits_so_transfer_is_fine(j):
    j.transit.delay(BUS, 4, 4)
    j.transit.delay(TRAIN, 4, 4)
    assert await j.tick("06:40") == []


async def test_trip_gone_from_timetable(j):
    await j.tick("05:35")
    j.transit.live[TRAIN.trip_id] = None
    assert "Не нахожу в расписании RB1 06:57" in (await j.tick("05:40"))[0]


async def test_departed_leg_no_longer_matters(j):
    await j.tick("06:30")
    j.transit.cancel(BUS)  # уже едем
    assert await j.tick("06:35") == []


async def test_service_down_told_once_and_cancel_still_reported(j):
    j.transit.fail = True
    sent = [m for t in ("05:35", "05:40", "05:45", "05:50", "05:55") for m in await j.tick(t)]
    assert sent == [ROUTES_DOWN]
    j.transit.fail = False
    assert await j.tick("06:00") == []


async def test_replacement_search_fails(j, monkeypatch):
    await j.tick("05:35")
    j.transit.cancel(BUS)

    async def down(*_):
        raise TransitousError
    monkeypatch.setattr(j.transit, "plan", down)
    assert "Отменён" in (await j.tick("05:40"))[0]


async def test_failed_send_is_repeated(j):
    await j.tick("05:35")
    j.transit.cancel(BUS)
    ok, j.jobs.send = j.jobs.send, AsyncMock(side_effect=OSError)
    with pytest.raises(OSError):
        await j.tick("05:40")
    j.jobs.send = ok
    assert "Отменён" in (await j.tick("05:45"))[0]


async def test_no_connection_told_once(j):
    j.transit.plans = []
    assert "не нашёл" in (await j.tick("05:00"))[0]
    assert await j.tick("05:05") == []


async def test_office_days_and_expired_dates(j):
    j.repo.delete_route(1)
    j.repo.add_route("id-A", "A", "id-B", "B", time(6, 30), "office")
    j.repo.add_route("id-A", "A", "id-B", "B", time(6, 30), "2026-12-17")
    j.transit.cancel(BUS)
    assert await j.tick("05:40") == [] and j.transit.calls == []
    assert [r.days for r in j.repo.get_routes()] == ["office"]
    j.repo.save_day(DayPlan(D, True))
    await j.tick("05:45")
    assert j.transit.calls


def test_route_days():
    def r(days):
        return Route(1, "a", "A", "b", "B", time(6), days)
    assert r("024").active(date(2026, 12, 18), False) and not r("024").active(date(2026, 12, 17), True)
    assert r("2026-12-18").active(D, False) and not r("2026-12-18").expired(D) and r("2026-12-18").expired(D + timedelta(1))
    assert not r("024").expired(D)


def test_route_ids_are_never_reused(env):
    for _ in range(2):
        env.repo.add_route("a", "A", "b", "B", time(6), "office")
        last = env.repo.get_routes()[-1].id
        env.repo.delete_route(last)
    assert last == 2


async def test_summary_shows_route_and_survives_outage(j):
    s = format_summary(await j.svc.summary(D))
    assert "A → B: Bus 1 06:32 → RB1 06:57, прибытие 07:20 (B)" in s and "Что надеть" in s
    assert "A → B" not in format_summary(await j.svc.summary(D + timedelta(days=1)))
    j.repo.add_route("id-A", "A", "id-B", "B", time(6, 30), "4")
    j.transit.fail = True
    assert "Расписание сейчас недоступно" in format_summary(await j.svc.summary(D))


# --- ввод в чате ---

async def press(r, data):
    msg = SimpleNamespace(answer=AsyncMock(), edit_text=AsyncMock(), edit_reply_markup=AsyncMock())
    cb = SimpleNamespace(data=data, from_user=SimpleNamespace(id=42), answer=AsyncMock(), message=msg)
    await r.router.propagate_event("callback_query", cb)
    return SimpleNamespace(cb=cb, msg=msg, text=msg.answer.await_args and msg.answer.await_args.args[0])


async def fill(r, env, days_step=True):
    env.transit.found = [("id-1", "Ort Bahnhof"), ("id-2", "Ort Markt")]
    assert "transitous.org/sources" in (await r.send_text("Маршруты")).text
    await press(r, "rt:add")
    kb = (await r.send_text("Ort")).reply_markup.inline_keyboard
    assert [b[0].text for b in kb] == ["Ort Bahnhof", "Ort Markt"]
    assert "Куда" in (await press(r, "rt:stop:1")).text
    await r.send_text("Ort")
    assert "Во сколько" in (await press(r, "rt:stop:0")).text
    assert "Во сколько" in (await r.send_text("утром")).text
    assert "В какие дни" in (await r.send_text("7:00")).text


async def test_add_route_by_weekdays(env):
    r = RouterEnv(env)
    await fill(r, env)
    assert (await press(r, "rt:done")).text is None  # ни одного дня
    for n in "4210":
        await press(r, f"rt:day:{n}")
    await press(r, "rt:day:1")
    assert "Ort Markt → Ort Bahnhof, 07:00, пн, ср, пт" in (await press(r, "rt:done")).text
    assert env.repo.get_routes() == [Route(1, "id-2", "Ort Markt", "id-1", "Ort Bahnhof", time(7), "024")]
    assert "Не понял" in (await r.send_text("7:00")).text  # ввод закончен
    p = await press(r, "rt:del:1")
    assert env.repo.get_routes() == [] and "пока нет" in p.msg.edit_text.await_args.args[0]


async def test_add_route_by_date_and_office(env):
    r = RouterEnv(env)
    await fill(r, env)
    assert "В какие дни" in (await r.send_text("завтра")).text
    assert "14.01.2027" in (await r.send_text("14.01")).text
    await fill(r, env)
    assert "в офисные дни" in (await press(r, "rt:office")).text
    assert [x.days for x in env.repo.get_routes()] == ["2027-01-14", "office"]


async def test_stale_buttons_and_failures(env):
    r = RouterEnv(env)
    for data in ("rt:stop:0", "rt:day:1", "rt:done", "rt:office"):
        assert (await press(r, data)).cb.answer.await_args.args[0] == ROUTE_LOST
    await press(r, "rt:add")
    assert "не нашёл" in (await r.send_text("Nirgendwo")).text
    env.transit.fail = True
    assert "недоступно" in (await r.send_text("Ort")).text
    assert "Записал" in (await r.send_text("19.12 15:30 Зубной")).text  # термин можно и посреди ввода


# --- клиент ---

def stop(name, dep=None, arr=None, late=0, **kw):
    def iso(t):
        return t.astimezone(tz=None).isoformat()
    s = {"name": name, "stopId": f"id-{name}", **kw}
    if dep:
        s |= {"scheduledDeparture": iso(at(dep)), "departure": iso(at(dep) + timedelta(minutes=late))}
    if arr:
        s |= {"scheduledArrival": iso(at(arr)), "arrival": iso(at(arr) + timedelta(minutes=late))}
    return s


def raw(line, a, b, live=True, **kw):
    return {"mode": "BUS", "displayName": line, "from": a, "to": b, "realTime": live, "tripId": "t1", **kw}


async def test_client(aioresponses):
    walk = {"mode": "WALK", "duration": 719}
    plan = re.compile(r"https://api\.transitous\.org/api/v5/plan.*")
    trip = re.compile(r"https://api\.transitous\.org/api/v5/trip.*")
    geo = re.compile(r"https://api\.transitous\.org/api/v1/geocode.*")
    itinerary = {"itineraries": [{"legs": [walk, raw("RB1 (123)", stop("A", dep="06:32"), stop("B", arr="06:50"), live=False), walk]},
                                 {"legs": [walk]}]}
    async with aiohttp.ClientSession() as s:
        c = TransitousClient(s, "https://example.test")
        aioresponses.get(plan, payload=itinerary)
        ((leg,),) = await c.plan("id-A", "id-B", at("06:30"))
        assert (leg.line, leg.walk_min, leg.dep.planned, leg.dep.delay_min) == ("RB1", 11, at("06:32"), None)
        request = next(iter(aioresponses.requests.items()))
        assert "time=2026-12-18T05:30:00Z" in str(request[0][1]) and "example.test" in request[1][0].kwargs["headers"]["User-Agent"]
        assert Leg.from_json(json.loads(json.dumps(asdict(leg), default=str))) == leg

        first, last = stop("0", dep="06:00"), stop("Z", arr="07:30")
        aioresponses.get(trip, payload={"legs": [raw("RB1", first, last, intermediateStops=[
            stop("A", dep="06:32", arr="06:31", late=4), stop("B", dep="06:51", arr="06:50", late=6)])]})
        fresh = await c.refresh(leg)
        assert (fresh.dep.delay_min, fresh.arr.delay_min, fresh.walk_min, fresh.cancelled) == (4, 6, 11, False)

        aioresponses.get(trip, payload={"legs": [raw("RB1", first, last, intermediateStops=[
            stop("A", dep="06:32"), stop("B", arr="06:50", cancelled=True)])]})  # высаживает раньше
        assert (await c.refresh(leg)).cancelled

        aioresponses.get(trip, status=404)
        aioresponses.get(plan, payload=itinerary)
        assert (await c.refresh(leg)).trip_id == "t1"
        aioresponses.get(trip, status=404)
        aioresponses.get(plan, payload={"itineraries": []})
        assert await c.refresh(leg) is None

        aioresponses.get(geo, payload=[
            {"name": "Ort Bahnhof", "id": "1", "areas": [{"name": "Ort", "default": True}]},
            {"name": "Rathaus", "id": "2", "areas": [{"name": "Ort", "default": True}]}, {"name": "Rathaus", "id": "3"},
            {"name": "Ort (Fluss) West", "id": "4", "areas": [{"name": "Ort am Fluss", "default": True}]}])
        assert await c.stops("Ort") == [("1", "Ort Bahnhof"), ("2", "Rathaus (Ort)"), ("3", "Rathaus"), ("4", "Ort (Fluss) West")]

        for bad in ({"status": 500}, {"payload": {"oops": 1}}, {"exception": TimeoutError()}):
            aioresponses.get(plan, **bad)
            with pytest.raises(TransitousError):
                await c.plan("a", "b", dt("2026-12-18 06:00"))
