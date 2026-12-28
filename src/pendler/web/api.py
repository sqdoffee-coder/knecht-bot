"""aiohttp-приложение: статика Mini App и JSON API (`/api/*` только с валидным initData)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from pathlib import Path

from aiohttp import web

from pendler.domain.week import week_monday
from pendler.models import BERLIN, DayPlan, Settings
from pendler.services import Pendler
from pendler.storage import Repo
from pendler.web.auth import AuthError, validate_init_data

_LOCAL = {"127.0.0.1", "::1"}


def _bad(msg: str) -> web.HTTPBadRequest:
    return web.HTTPBadRequest(text=f'{{"error": "{msg}"}}', content_type="application/json")


def _date(s: str) -> date:
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        raise _bad("bad date") from None


def _day(d: date, plan: DayPlan | None) -> dict:
    return {"date": d.isoformat(), "office": plan is not None and plan.office}


def _hm(t: time | None) -> str | None:
    return t.strftime("%H:%M") if t else None


def _settings(s: Settings) -> dict:
    return {"summary_time": _hm(s.summary_time),
            "sunday_ask_time": _hm(s.sunday_ask_time), "default_out_time": _hm(s.default_out_time),
            "default_home_time": _hm(s.default_home_time), "evening_time": _hm(s.evening_time),
            "termin_lead_min": s.termin_lead_min, "delay_threshold_min": s.delay_threshold_min}


def _apply_settings(s: Settings, body: dict) -> Settings:
    times = ("summary_time", "sunday_ask_time", "default_out_time", "default_home_time", "evening_time")
    ints = {"delay_threshold_min": 1, "termin_lead_min": 0}  # поле → минимум
    changes = {}
    try:
        for key in times:
            if body.get(key):
                changes[key] = time.fromisoformat(body[key])
        if "evening_time" in body and not body["evening_time"]:
            changes["evening_time"] = None  # пусто = выключена
        for key, low in ints.items():
            if body.get(key) not in (None, ""):
                value = int(body[key])
                if not low <= value <= 120:
                    raise ValueError(key)
                changes[key] = value
    except (TypeError, ValueError):
        raise _bad("bad settings") from None
    return replace(s, **changes)


def make_app(svc: Pendler, repo: Repo, bot_token: str, allowed_user_id: int, static_dir: Path,
             on_settings_changed: Callable[[], None], dev: bool = False,
             clock: Callable[[], datetime] = lambda: datetime.now(BERLIN)) -> web.Application:

    @web.middleware
    async def auth(request: web.Request, handler):
        if request.path.startswith("/api/") and not (dev and request.remote in _LOCAL):
            try:
                validate_init_data(request.headers.get("X-Telegram-Init-Data", ""), bot_token, allowed_user_id)
            except AuthError:
                return web.json_response({"error": "unauthorized"}, status=401)
        return await handler(request)

    async def healthz(_):
        return web.Response(text="ok")

    async def index(_):
        return web.FileResponse(static_dir / "index.html")

    async def today(request):
        s = await svc.summary(clock().date(), request.query.get("context", "office"))
        weather = None
        if s.weather:
            points = list(s.weather.values())
            def card(w):
                return {"temp": round(w.temp_max), "description": f"ощущается {w.feels_min:.0f}°",
                        "rain_prob": w.rain_prob_max, "precip_mm": w.rain_mm_max}
            weather = {"office": card(points[0].morning), "home": card(points[-1].day)}
        return web.json_response({
            "day": s.day.isoformat(), "plan": _day(s.day, s.plan), "weather": weather, "outfit": s.outfit, "notes": s.notes,
            "termine": [f"{t.at:%H:%M} {t.text}" for t in s.termine], "routes": s.routes})

    def week_json(monday: date) -> web.Response:
        plans = repo.get_week(monday)
        days = [monday + timedelta(days=i) for i in range(7)]
        return web.json_response({"monday": monday.isoformat(), "days": [_day(d, plans.get(d)) for d in days]})

    async def week(request):
        return week_json(week_monday(_date(request.query.get("monday", ""))))

    async def put_day(request):
        d = _date(request.match_info["date"])
        try:
            body = await request.json()
        except ValueError:
            raise _bad("bad json") from None
        office = body.get("office")
        return web.json_response(_day(d, svc.set_day(d, office is True or office == "office")))

    async def copy_previous(request):
        try:
            monday = week_monday(_date((await request.json()).get("monday")))
        except (ValueError, AttributeError):
            raise _bad("bad json") from None
        svc.copy_previous_week(monday)
        return week_json(monday)

    async def get_settings(_):
        return web.json_response(_settings(repo.get_settings()))

    async def put_settings(request):
        try:
            body = await request.json()
        except ValueError:
            raise _bad("bad json") from None
        s = _apply_settings(repo.get_settings(), body)
        repo.save_settings(s)
        on_settings_changed()
        return web.json_response(_settings(s))

    app = web.Application(middlewares=[auth])
    app.router.add_get("/healthz", healthz)
    app.router.add_get("/", index)
    app.router.add_static("/static/", static_dir)
    app.router.add_get("/api/today", today)
    app.router.add_get("/api/week", week)
    app.router.add_put("/api/day/{date}", put_day)
    app.router.add_post("/api/week/copy-previous", copy_previous)
    app.router.add_get("/api/settings", get_settings)
    app.router.add_put("/api/settings", put_settings)
    return app
