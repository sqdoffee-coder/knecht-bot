"""Сервисный слой: собирает сводку, неделю и слежку за маршрутами из провайдеров и domain-функций."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Literal, Protocol

from pendler.domain.alerts import AlertKind, TrackState, decide
from pendler.domain.outfit import DayWeather, OutfitAdvisor
from pendler.domain.routes import assess
from pendler.domain.week import copy_week
from pendler.models import BERLIN, DayPlan, Leg, Route, Termin
from pendler.providers.transitous import TransitousError
from pendler.providers.weather import WeatherError, WeatherHour, summarize
from pendler.storage import Repo
from pendler.texts import (NO_CONNECTION, NO_REPLACEMENT, REPLACEMENT, ROUTES_UNAVAILABLE, WEATHER_UNAVAILABLE,
                           format_alert, format_connection, format_route)

_NEEDS_REPLACEMENT = {AlertKind.CANCELLED, AlertKind.TRANSFER_BROKEN, AlertKind.MISSING}
_WATCH_AHEAD = timedelta(minutes=60)


class TransitProvider(Protocol):
    async def stops(self, text: str) -> list[tuple[str, str]]: ...
    async def plan(self, origin_id: str, dest_id: str, at: datetime) -> list[list[Leg]]: ...
    async def refresh(self, leg: Leg) -> Leg | None: ...


class WeatherProvider(Protocol):
    async def hourly(self, lat: float, lon: float) -> list[WeatherHour]: ...


@dataclass
class Summary:
    day: date
    plan: DayPlan
    weather: dict[str, DayWeather] | None
    outfit: str | None
    notes: list[str] = field(default_factory=list)
    termine: list[Termin] = field(default_factory=list)
    routes: list[str] = field(default_factory=list)


@dataclass
class OutMessage:
    text: str
    buttons: list[tuple[str, str]] = field(default_factory=list)
    silent: bool = False


def route_key(r: Route, d: date) -> str:
    return f"route:{r.id}:{d}"


def _pin(legs: list[Leg], state: TrackState | None) -> str:
    return json.dumps({"legs": [asdict(leg) for leg in legs], "state": state and asdict(state)}, default=str)


class Pendler:
    def __init__(self, repo: Repo, transit: TransitProvider, weather: WeatherProvider, advisor: OutfitAdvisor):
        self.repo = repo
        self.transit = transit
        self.weather = weather
        self.advisor = advisor

    # --- сводка ----------------------------------------------------------------

    async def summary(self, d: date, context: Literal["office", "walk"] = "office") -> Summary:
        notes: list[str] = []

        def hour(h: int) -> datetime:
            return datetime.combine(d, time(h), BERLIN)

        weather: dict[str, DayWeather] | None = {}
        try:
            for name, (lat, lon) in self.repo.get_settings().weather_points.items():
                hours = await self.weather.hourly(lat, lon)
                weather[name] = DayWeather(summarize(hours, hour(6), hour(9)), summarize(hours, hour(9), hour(18)))
        except (WeatherError, ValueError):
            weather = None
            notes.append(WEATHER_UNAVAILABLE)
        outfit = None
        if weather:
            points = list(weather.values())
            outfit = self.advisor.advise(DayWeather(points[0].morning, points[-1].day), context)

        routes: list[str] = []
        try:
            for r in self.repo.get_routes():
                if self.route_active(r, d):
                    legs, _ = await self._connection(r, d)
                    routes.append(f"{r.origin} → {r.dest}: {format_connection(legs) if legs else NO_CONNECTION}")
        except TransitousError:
            notes.append(ROUTES_UNAVAILABLE)
        return Summary(d, self.repo.get_day(d) or DayPlan(d, False), weather, outfit, notes, self.termine_on(d), routes)

    def termine_on(self, d: date) -> list[Termin]:
        start = datetime.combine(d, time(0), BERLIN)
        return self.repo.get_termine(start, start + timedelta(days=1))

    # --- маршруты --------------------------------------------------------------

    def route_active(self, r: Route, d: date) -> bool:
        plan = self.repo.get_day(d)
        return r.active(d, office=plan is not None and plan.office)

    async def _connection(self, r: Route, d: date) -> tuple[list[Leg], TrackState | None]:
        """Соединение дня закрепляется при первом запросе: отменённый рейс из поиска просто пропадает."""
        if raw := self.repo.get_meta(route_key(r, d)):
            pin = json.loads(raw)
            return [Leg.from_json(x) for x in pin["legs"]], TrackState(**pin["state"]) if pin["state"] else None
        start = datetime.combine(d, r.at, BERLIN)
        plans = await self.transit.plan(r.origin_id, r.dest_id, start)
        if not plans:
            return [], None
        # опоздавший более ранний рейс тоже отправляется «после start», но нужен рейс по расписанию
        legs = next((p for p in plans if p[0].dep.planned >= start), plans[0])
        self.repo.set_meta(route_key(r, d), _pin(legs, None))
        return legs, None

    async def check_route(self, r: Route, now: datetime) -> tuple[OutMessage | None, str | None]:
        """Сообщение (если есть о чём) и новое состояние; сохраняет его вызывающий, когда сообщение ушло."""
        d = now.date()
        title = format_route(r)
        legs, prev = await self._connection(r, d)
        if not legs:
            told = self.repo.get_meta(route_key(r, d))
            return (None, None) if told else (OutMessage(f"{title}\n{NO_CONNECTION}"), _pin([], None))
        # shortcut: маршрут сразу после полуночи не проверяется накануне, а только с 00:00
        if not datetime.combine(d, r.at, BERLIN) - _WATCH_AHEAD <= now <= legs[-1].dep.effective:
            return None, None

        fresh = [await self.transit.refresh(leg) for leg in legs]
        snap, bad = assess(legs, fresh, now)
        legs = [f or leg for f, leg in zip(fresh, legs, strict=True)]
        alerts, state = decide(prev, snap, self.repo.get_settings().delay_threshold_min)
        if not alerts:
            return None, _pin(legs, state)
        lines = [title, *(format_alert(k, legs, bad, snap.delay_min) for k in alerts)]
        if _NEEDS_REPLACEMENT & set(alerts):
            alt = await self._replacement(r, legs, bad, now)
            lines.append(REPLACEMENT.format(connection=format_connection(alt)) if alt else NO_REPLACEMENT)
            # дальше следим за заменой, а без неё не за чем
            legs, state = (legs[:bad] + alt if alt else []), None
        return OutMessage("\n".join(lines)), _pin(legs, state)

    async def _replacement(self, r: Route, legs: list[Leg], bad: int, now: datetime) -> list[Leg] | None:
        """Другой путь с места, где сломалось: от начала маршрута или от пересадки."""
        if bad:
            origin_id, at = legs[bad - 1].destination_id, legs[bad - 1].arr.effective
        else:
            origin_id, at = r.origin_id, datetime.combine(now.date(), r.at, BERLIN)
        try:
            plans = await self.transit.plan(origin_id, r.dest_id, max(now, at))
        except TransitousError:
            return None  # об отмене лучше написать без замены, чем промолчать
        return next((p for p in plans if not any(x.cancelled or x.trip_id == legs[bad].trip_id for x in p)), None)

    # --- день / неделя ---------------------------------------------------------

    def set_day(self, d: date, office: bool) -> DayPlan:
        plan = DayPlan(d, office)
        self.repo.save_day(plan)
        return plan

    def copy_previous_week(self, monday: date) -> dict[date, DayPlan]:
        new = copy_week(self.repo.get_week(monday - timedelta(days=7)), monday)
        for plan in new.values():
            self.repo.save_day(plan)
        return new

    def week_answered(self, monday: date) -> bool:
        """Нажал «Сохранить» или уже отметил хоть один день (в чате либо в приложении)."""
        return bool(self.repo.get_meta(f"week_answered:{monday.isoformat()}") or self.repo.get_week(monday))

    async def auto_copy_if_unanswered(self, monday: date) -> bool:
        if self.week_answered(monday):
            return False
        if not any(p.office for p in self.repo.get_week(monday - timedelta(days=7)).values()):
            return False
        self.copy_previous_week(monday)
        self.repo.set_meta(f"week_answered:{monday.isoformat()}", "auto")
        return True
