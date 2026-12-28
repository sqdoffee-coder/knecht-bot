"""Задания APScheduler: сводки, маршруты, дождь, термины, сервер, вопросы про неделю."""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from pendler.bot.keyboards import week_kb
from pendler.domain.week import week_monday
from pendler.models import BERLIN, Settings
from pendler.providers.prometheus import PrometheusClient, PrometheusError
from pendler.providers.transitous import TransitousError
from pendler.providers.weather import WeatherError, summarize
from pendler.services import OutMessage, Pendler, route_key
from pendler.storage import Repo
from pendler.texts import (ASK_WEEK, MONITORING_DOWN, RAIN_HOME, RAIN_OUT, REMIND_WEEK, ROUTES_DOWN, WEEK_COPIED,
                           WEEK_EMPTY, format_summary, format_termin)

log = logging.getLogger(__name__)

_FAILS_BEFORE_NOTICE = 3
_RAIN_AHEAD = timedelta(minutes=30)
_DOWN_BEFORE_NOTICE = timedelta(minutes=10)


class Jobs:
    def __init__(self, svc: Pendler, repo: Repo, send: Callable[[OutMessage], Awaitable[None]],
                 clock: Callable[[], datetime] = lambda: datetime.now(BERLIN),
                 prom: PrometheusClient | None = None):
        self.svc, self.repo, self.send, self.clock, self.prom = svc, repo, send, clock, prom

    async def morning(self) -> None:
        await self._send_summary(self.clock().date())

    async def evening(self) -> None:
        await self._send_summary(self.clock().date() + timedelta(days=1))

    async def _send_summary(self, d: date) -> None:
        now = self.clock()
        plan = self.repo.get_day(d)
        office = plan is not None and plan.office
        if not office and not self.svc.termine_on(d):
            return
        s = await self.svc.summary(d, "office" if office else "walk")
        await self.send(OutMessage(format_summary(s)))
        self.repo.set_meta("last_summary_ok", now.isoformat())
        rain = any(w.rain_from for dw in (s.weather or {}).values() for w in (dw.morning, dw.day))
        self.repo.set_meta(f"rain_told:{d}", "1" if rain else "")

    async def rain(self, text: str, point: int) -> None:
        """За 30 мин до дороги: дождь в ближайший час пути, если сводка о нём не говорила."""
        now = self.clock()
        leave = now + _RAIN_AHEAD
        plan = self.repo.get_day(leave.date())
        if plan is None or not plan.office or self.repo.get_meta(f"rain_told:{leave.date()}"):
            return
        lat, lon = list(self.repo.get_settings().weather_points.values())[point]
        try:
            w = summarize(await self.svc.weather.hourly(lat, lon),
                          now.replace(minute=0, second=0, microsecond=0), leave + timedelta(hours=1))
        except (WeatherError, ValueError) as exc:
            log.warning("rain check skipped: %s", exc)
            return
        if w.rain_from:
            await self.send(OutMessage(text.format(prob=w.rain_prob_max)))

    async def termine(self) -> None:
        now = self.clock()
        lead = timedelta(minutes=self.repo.get_settings().termin_lead_min)
        for t in self.repo.get_termine(now, now + lead + timedelta(minutes=1), unreminded=True):
            await self.send(OutMessage("Скоро термин: " + format_termin(t)))
            self.repo.mark_reminded(t.id)

    async def server(self) -> None:
        """Пишет о проблеме, если она держится 10 мин, и один раз, когда она ушла."""
        now = self.clock()
        state = json.loads(self.repo.get_meta("watch") or "{}")
        try:
            found = await self.prom.problems(set(state))
        except PrometheusError as exc:
            log.warning("prometheus: %s", exc)
            found = {name: p["text"] for name, p in state.items()} | {"мониторинг": MONITORING_DOWN}
        news = []
        for name, text in found.items():
            p = state.setdefault(name, {"since": now.isoformat(), "told": False})
            p["text"] = text
            if not p["told"] and now - datetime.fromisoformat(p["since"]) >= _DOWN_BEFORE_NOTICE:
                p["told"] = True
                news.append(text)
        for name in [n for n in state if n not in found]:
            if state.pop(name)["told"]:
                news.append(f"{name}: снова в порядке")
        if news:
            await self.send(OutMessage("Сервер\n" + "\n".join(news), silent=not 6 <= now.hour < 23))
        self.repo.set_meta("watch", json.dumps(state, ensure_ascii=False))

    async def routes(self) -> None:
        now = self.clock()
        try:
            for r in self.repo.get_routes():
                if r.expired(now.date()):
                    self.repo.delete_route(r.id)
                elif self.svc.route_active(r, now.date()):
                    message, state = await self.svc.check_route(r, now)
                    if message:
                        await self.send(message)
                    if state:
                        self.repo.set_meta(route_key(r, now.date()), state)
        except TransitousError as exc:
            log.warning("transitous: %s", exc)
            fails = int(self.repo.get_meta("route_fails") or 0) + 1
            if fails == _FAILS_BEFORE_NOTICE:
                await self.send(OutMessage(ROUTES_DOWN))
            self.repo.set_meta("route_fails", str(fails))
        else:
            self.repo.set_meta("route_fails", "0")

    def _next_monday(self):
        return week_monday(self.clock().date() + timedelta(days=7))

    def _week_buttons(self, monday) -> list[tuple[str, str]]:
        kb = week_kb(self.repo.get_week(monday), monday)
        return [(b.text, b.callback_data) for row in kb.inline_keyboard for b in row]

    async def sunday_ask(self) -> None:
        monday = self._next_monday()
        await self.send(OutMessage(ASK_WEEK, self._week_buttons(monday)))

    async def sunday_remind(self) -> None:
        monday = self._next_monday()
        if self.svc.week_answered(monday):
            return
        await self.send(OutMessage(REMIND_WEEK, self._week_buttons(monday)))

    async def monday_autocopy(self) -> None:
        monday = week_monday(self.clock().date())
        if self.svc.week_answered(monday):
            return
        copied = await self.svc.auto_copy_if_unanswered(monday)
        await self.send(OutMessage(WEEK_COPIED if copied else WEEK_EMPTY, silent=True))  # 05:00, без звука


def schedule(scheduler: AsyncIOScheduler, jobs: Jobs, settings: Settings) -> None:
    """Пересоздаёт расписание (вызывается и при смене настроек)."""
    jobs.scheduler = scheduler

    def cron(t, **kw):
        return CronTrigger(hour=t.hour, minute=t.minute, timezone=BERLIN, **kw)

    def before(t):
        return cron((datetime.combine(date.min + timedelta(days=1), t) - _RAIN_AHEAD).time())

    entries = {
        "morning": (jobs.morning, cron(settings.summary_time)),
        "sunday_ask": (jobs.sunday_ask, cron(settings.sunday_ask_time, day_of_week="sun")),
        "sunday_remind": (jobs.sunday_remind, cron(settings.sunday_reminder_time, day_of_week="sun")),
        "monday_autocopy": (jobs.monday_autocopy, CronTrigger(day_of_week="mon", hour=5, minute=0, timezone=BERLIN)),
        "routes": (jobs.routes, IntervalTrigger(minutes=5, timezone=BERLIN)),
        "termine": (jobs.termine, IntervalTrigger(minutes=1, timezone=BERLIN)),
        "rain_out": (jobs.rain, before(settings.default_out_time), RAIN_OUT, 0),
        "rain_home": (jobs.rain, before(settings.default_home_time), RAIN_HOME, -1),
    }
    if settings.evening_time:
        entries["evening"] = (jobs.evening, cron(settings.evening_time))
    if jobs.prom:
        entries["server"] = (jobs.server, IntervalTrigger(minutes=5, timezone=BERLIN))
    scheduler.remove_all_jobs()
    for job_id, (func, trigger, *args) in entries.items():
        scheduler.add_job(func, trigger, args, id=job_id, misfire_grace_time=300)
