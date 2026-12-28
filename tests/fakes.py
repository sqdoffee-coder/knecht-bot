"""Fakes for the service/web/bot tests: no network calls."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from pendler.models import Leg
from pendler.providers.transitous import TransitousError
from pendler.providers.weather import WeatherError, WeatherHour


@dataclass
class FakeTransit:
    """plans: соединения; live: trip_id → поездка с живыми данными (None = рейс исчез)."""

    plans: list[list[Leg]] = field(default_factory=list)
    live: dict[str, Leg | None] = field(default_factory=dict)
    found: list[tuple[str, str]] = field(default_factory=list)
    fail: bool = False
    calls: list[tuple] = field(default_factory=list)

    def _call(self, *what) -> None:
        self.calls.append(what)
        if self.fail:
            raise TransitousError("fake down")

    async def stops(self, text: str) -> list[tuple[str, str]]:
        self._call("stops", text)
        return self.found

    async def plan(self, origin_id: str, dest_id: str, at: datetime) -> list[list[Leg]]:
        self._call("plan", origin_id, dest_id, at)
        return [p for p in self.plans if p[0].origin_id == origin_id and p[0].dep.effective >= at]

    async def refresh(self, leg: Leg) -> Leg | None:
        self._call("refresh", leg.trip_id)
        return self.live.get(leg.trip_id, leg)

    def delay(self, leg: Leg, dep: int, arr: int) -> None:
        def late(t, minutes):
            return replace(t, realtime=t.planned + timedelta(minutes=minutes))
        self.live[leg.trip_id] = replace(leg, dep=late(leg.dep, dep), arr=late(leg.arr, arr))

    def cancel(self, leg: Leg) -> None:
        self.live[leg.trip_id] = replace(leg, cancelled=True)


@dataclass
class FakeWeather:
    """WeatherProvider fake: returns canned hours regardless of args."""

    hours: list[WeatherHour] = field(default_factory=list)
    fail: bool = False

    async def hourly(self, lat: float, lon: float) -> list[WeatherHour]:
        if self.fail:
            raise WeatherError("fake weather down")
        return list(self.hours)
