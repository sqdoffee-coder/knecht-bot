import json
import time
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from builders import at
from test_auth import TOKEN, U42, sign
from pendler.web.api import make_app

STATIC = Path(__file__).resolve().parents[2] / "src" / "pendler" / "web" / "static"


class Changed:
    called = False

    def __call__(self):
        self.called = True


@pytest.fixture
def changed():
    return Changed()


@pytest.fixture
async def client(env, changed):
    app = make_app(env.svc, env.repo, TOKEN, 42, STATIC, changed, clock=lambda: at("06:00"))
    async with TestClient(TestServer(app)) as c:
        yield c


def auth():
    return {"X-Telegram-Init-Data": sign({"user": U42, "auth_date": int(time.time())})}


async def test_api_requires_auth(client):
    assert (await client.get("/api/today")).status == 401


async def test_api_rejects_foreign_user(client):
    bad = {"X-Telegram-Init-Data": sign({"user": json.dumps({"id": 7}), "auth_date": int(time.time())})}
    assert (await client.get("/api/today", headers=bad)).status == 401


async def test_healthz_open(client):
    assert (await client.get("/healthz")).status == 200


async def test_index_served(client):
    r = await client.get("/")
    assert r.status == 200 and "static/app.js" in await r.text()
    assert (await client.get("/static/app.js")).status == 200


async def test_today(client):
    data = await (await client.get("/api/today?context=office", headers=auth())).json()
    assert data["routes"] == [] and data["termine"] == []
    assert data["weather"]["office"]["temp"] == 3 and data["outfit"]


async def test_put_day_and_week(client):
    r = await client.put("/api/day/2026-12-21", json={"office": True}, headers=auth())
    assert r.status == 200
    week = await (await client.get("/api/week?monday=2026-12-21", headers=auth())).json()
    assert week["days"][0]["office"] is True and len(week["days"]) == 7


async def test_settings_put_triggers_reschedule(client, changed):
    r = await client.put("/api/settings", json={"summary_time": "06:15"}, headers=auth())
    assert r.status == 200 and (await r.json())["summary_time"] == "06:15" and changed.called


@pytest.mark.parametrize("bad", ["abc", 0, 121])
async def test_bad_settings_400(client, changed, bad):
    r = await client.put("/api/settings", json={"delay_threshold_min": bad}, headers=auth())
    assert r.status == 400 and not changed.called


async def test_bad_date_400(client):
    assert (await client.put("/api/day/2026-13-40", json={"office": True}, headers=auth())).status == 400


async def test_copy_previous(client, env):
    await client.put("/api/day/2026-12-14", json={"office": True}, headers=auth())
    week = await (await client.post("/api/week/copy-previous", json={"monday": "2026-12-21"}, headers=auth())).json()
    assert week["days"][0]["office"] is True
