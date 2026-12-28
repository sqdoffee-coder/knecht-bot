"""v2: присмотр за сервером, вечерняя сводка, дождь, термины."""

import json
import re
from dataclasses import replace
from datetime import datetime, time, timedelta

import aiohttp
import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from builders import at, dt
from conftest import D
from pendler.domain.termin import parse_termin
from pendler.models import BERLIN, DayPlan, Settings
from pendler.providers.prometheus import PrometheusClient, PrometheusError
from pendler.scheduler import Jobs, schedule
from pendler.texts import RAIN_OUT, TERMIN_PAST
from test_handlers import RouterEnv


class FakeProm:
    found: dict = {}
    fail = False

    async def problems(self, known):
        if self.fail:
            raise PrometheusError("down")
        return dict(self.found)


@pytest.fixture
def j(env):
    class E:
        now, sent, prom, repo, svc = at("12:00"), [], FakeProm(), env.repo, env.svc

        async def send(self, m):
            self.sent.append(m)
    e = E()
    e.sent = []
    e.weather = env.weather
    e.jobs = Jobs(env.svc, env.repo, e.send, clock=lambda: e.now, prom=e.prom)
    return e


# --- сервер ---

async def test_server_waits_10_min_then_tells_once_and_recovers(j):
    j.prom.found = {"media/sonarr": "media/sonarr: сервис не работает"}
    for minute in (0, 5, 10, 15):
        j.now = at("12:00") + timedelta(minutes=minute)
        await j.jobs.server()
    assert len(j.sent) == 1 and "sonarr" in j.sent[0].text and not j.sent[0].silent
    j.prom.found = {}
    await j.jobs.server()
    await j.jobs.server()
    assert len(j.sent) == 2 and "снова в порядке" in j.sent[1].text


async def test_server_short_blip_is_quiet_and_night_is_silent(j):
    j.prom.found = {"a/b": "a/b: сервис не работает"}
    await j.jobs.server()
    j.prom.found = {}
    j.now = at("12:15")
    await j.jobs.server()
    assert j.sent == []
    j.prom.found = {"a/b": "x"}
    for t in ("23:30", "23:45"):
        j.now = at(t)
        await j.jobs.server()
    assert j.sent[0].silent


async def test_prometheus_down_does_not_report_recovery(j):
    j.prom.found = {"a/b": "a/b: сервис не работает"}
    for t in ("12:00", "12:10"):
        j.now = at(t)
        await j.jobs.server()
    j.prom.fail = True
    for t in ("12:15", "12:25"):
        j.now = at(t)
        await j.jobs.server()
    assert len(j.sent) == 2 and "Prometheus" in j.sent[1].text and "снова" not in j.sent[1].text


async def test_failed_send_is_retried(j):
    j.repo.set_meta("watch", json.dumps({"a/b": {"since": at("11:00").isoformat(), "told": False, "text": "x"}}))
    j.prom.found = {"a/b": "x"}
    ok = j.jobs.send

    async def broken(_):
        raise OSError
    j.jobs.send = broken
    with pytest.raises(OSError):
        await j.jobs.server()
    j.jobs.send = ok
    await j.jobs.server()
    assert len(j.sent) == 1


def _answer(aioresponses, *results):
    for rows in results:
        aioresponses.get(re.compile("http://prom/.*"), payload={"data": {"result": [
            {"metric": m, "value": [0, v]} for m, v in rows]}})


async def test_prometheus_client(aioresponses):
    disk = [({"mountpoint": "/"}, "0.11"), ({"mountpoint": "/mnt/hdd"}, "0.05")]
    down = [({"namespace": "media", "deployment": "sonarr"}, "0")]
    async with aiohttp.ClientSession() as s:
        c = PrometheusClient(s, "http://prom")
        _answer(aioresponses, [({}, "18")], down, disk)
        assert set(await c.problems(set())) == {"media/sonarr", "диск /mnt/hdd"}
        _answer(aioresponses, [({}, "18")], [], disk)
        assert set(await c.problems({"диск /"})) == {"диск /", "диск /mnt/hdd"}
        _answer(aioresponses, [])
        with pytest.raises(PrometheusError):
            await c.problems(set())


# --- вечер и дождь ---

async def test_evening_only_before_office_or_termin(j):
    j.now = at("21:00") - timedelta(days=1)
    await j.jobs.evening()
    assert j.sent == []
    j.repo.add_termin(at("15:30"), "Зубной")
    await j.jobs.evening()
    assert "18.12" in j.sent[0].text and "Термин: 15:30 Зубной" in j.sent[0].text


def _rain(j, hour):
    j.weather.hours = [replace(h, rain_prob=80) if h.at.hour == hour else h for h in j.weather.hours]


async def test_rain_warns_only_if_summary_was_silent(j):
    j.repo.save_day(DayPlan(D, True))
    j.now = at("06:00")
    await j.jobs.morning()
    j.now = at("06:30")
    await j.jobs.rain(RAIN_OUT, 0)
    assert len(j.sent) == 1  # сухо
    _rain(j, 7)
    await j.jobs.rain(RAIN_OUT, 0)
    assert len(j.sent) == 2 and "80%" in j.sent[1].text
    await j.jobs.morning()  # сводка уже говорит о дожде
    await j.jobs.rain(RAIN_OUT, 0)
    assert len(j.sent) == 3


async def test_rain_ignores_home_day_and_weather_errors(j):
    _rain(j, 7)
    j.now = at("06:30")
    await j.jobs.rain(RAIN_OUT, 0)
    j.repo.save_day(DayPlan(D, True))
    j.weather.fail = True
    await j.jobs.rain(RAIN_OUT, 0)
    assert j.sent == []


def test_schedule_evening_off_and_rain_times(j):
    sched = AsyncIOScheduler(timezone=BERLIN)
    schedule(sched, j.jobs, Settings())
    ids = {x.id for x in sched.get_jobs()}
    assert {"evening", "server"} <= ids and "hour='6', minute='30'" in str(sched.get_job("rain_out").trigger)
    schedule(sched, j.jobs, Settings(evening_time=None))
    assert ids - {x.id for x in sched.get_jobs()} == {"evening"}


def test_old_settings_json_still_loads():
    d = json.loads(Settings().to_json())
    del d["evening_time"], d["termin_lead_min"]
    assert Settings.from_json(json.dumps(d)) == Settings()
    assert Settings.from_json(Settings(evening_time=None).to_json()).evening_time is None


# --- термины ---

@pytest.mark.parametrize("text,expected", [
    ("14.01 15:30 Зубной", "2027-01-14 15:30"), ("20.12. 9.05  Фризёр у вокзала", "2026-12-20 09:05"),
    ("1.2.27 08:00 X", "2027-02-01 08:00"), ("01.02.2028 08:00 X", "2028-02-01 08:00"),
    ("31.02 10:00 X", None), ("14.01 25:00 X", None), ("14.01 15:30", None), ("17:30", None), ("привет", None)])
def test_parse_termin(text, expected):
    got = parse_termin(text, at("12:00"))
    assert (got and got[0]) == (expected and dt(expected))


async def test_termin_add_list_delete(env):
    r = RouterEnv(env)  # часы: 18.12 16:00
    assert "Напомню за 60 мин" in (await r.send_text("19.12 15:30 Зубной")).text
    assert "Напомню" not in (await r.send_text("18.12 16:30 Скоро")).text
    assert (await r.send_text("18.12.2026 10:00 Поздно")).text == TERMIN_PAST
    lst = await r.send_text("Термины")
    assert "сб 19.12 15:30 Зубной" in lst.text and len(lst.reply_markup.inline_keyboard) == 2


async def test_termin_delete(env, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    env.repo.add_termin(dt("2026-12-19 15:30"), "Зубной")
    msg = SimpleNamespace(edit_text=AsyncMock())
    cb = SimpleNamespace(data="tm:del:1", from_user=SimpleNamespace(id=42), answer=AsyncMock(), message=msg)
    await RouterEnv(env).router.propagate_event("callback_query", cb)
    assert env.repo.get_termine(at("00:00")) == [] and "Терминов нет" in msg.edit_text.await_args.args[0]


async def test_termin_reminder_once(j):
    j.repo.add_termin(at("15:30"), "Зубной")
    for t in ("14:28", "14:30", "14:31"):
        j.now = at(t)
        await j.jobs.termine()
    assert [m.text for m in j.sent] == ["Скоро термин: пт 18.12 15:30 Зубной"]


async def test_api_settings_and_today(env):
    from aiohttp.test_utils import TestClient, TestServer
    from test_api import STATIC, auth
    from test_auth import TOKEN
    from pendler.web.api import make_app
    env.repo.add_termin(at("15:30"), "<b>Зубной</b>")
    app = make_app(env.svc, env.repo, TOKEN, 42, STATIC, lambda: None, clock=lambda: at("06:00"))
    async with TestClient(TestServer(app)) as c:
        assert (await (await c.get("/api/today", headers=auth())).json())["termine"] == ["15:30 <b>Зубной</b>"]
        s = await (await c.put("/api/settings", json={"evening_time": None, "termin_lead_min": "30"}, headers=auth())).json()
        assert s["evening_time"] is None and s["termin_lead_min"] == 30
        s = await (await c.put("/api/settings", json={"summary_time": "06:10"}, headers=auth())).json()
        assert s["evening_time"] is None  # не присланное поле не меняется
    assert env.repo.get_settings().evening_time is None and isinstance(env.repo.get_settings().default_home_time, time)
