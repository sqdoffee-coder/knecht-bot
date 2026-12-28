"""Клиент Transitous (MOTIS): поиск остановок, соединения, живое состояние рейса. Ключ не нужен."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import aiohttp

from pendler.models import BERLIN, Leg, StopTime

_URL = "https://api.transitous.org/api/"


class TransitousError(Exception):
    """Сервис недоступен или ответил некорректно."""


class TransitousClient:
    def __init__(self, session: aiohttp.ClientSession, contact: str) -> None:
        self._session = session
        # Правила сервиса требуют в User-Agent название, версию и контакт
        self._headers = {"User-Agent": f"knecht-bot/0.2 (+{contact})"}

    async def _get(self, path: str, parse: Callable[[Any], Any], **params) -> Any:
        """Разобранный ответ или None при 404 (рейс или остановка неизвестны)."""
        try:
            async with self._session.get(_URL + path, params=params, headers=self._headers,
                                         timeout=aiohttp.ClientTimeout(total=20)) as resp:
                if resp.status == 404:
                    return None
                resp.raise_for_status()
                return parse(await resp.json())
        except (aiohttp.ClientError, TimeoutError, KeyError, TypeError, ValueError) as exc:
            raise TransitousError(f"{path}: {type(exc).__name__}") from exc

    async def stops(self, text: str) -> list[tuple[str, str]]:
        """До шести остановок: (id, название)."""
        def parse(rows):
            found: dict[str, str] = {}
            for r in rows:
                town = next((a["name"] for a in r.get("areas", []) if a.get("default")), "")
                found.setdefault(r["name"] if town.split(" ")[0] in r["name"] else f"{r['name']} ({town})", r["id"])
            return [(stop_id, name) for name, stop_id in found.items()][:6]
        return await self._get("v1/geocode", parse, text=text, type="STOP", language="de") or []

    async def plan(self, origin_id: str, dest_id: str, at: datetime) -> list[list[Leg]]:
        """Соединения с отправлением не раньше at, по времени."""
        def parse(data):
            return [legs for it in data["itineraries"] if (legs := _rides(it["legs"]))]
        return await self._get("v5/plan", parse, fromPlace=origin_id, toPlace=dest_id, numItineraries=3,
                               time=at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")) or []

    async def refresh(self, leg: Leg) -> Leg | None:
        """Та же поездка с живыми данными; None — её больше нет в расписании."""
        def parse(trip):
            stops = [(t, s) for t in trip["legs"] for s in (t["from"], *t.get("intermediateStops", []), t["to"])]
            start = next((x for x in stops if x[1]["name"] == leg.origin
                          and _time(x[1].get("scheduledDeparture")) == leg.dep.planned), None)
            end = next((s for _, s in stops if s["name"] == leg.destination
                        and _time(s.get("scheduledArrival")) == leg.arr.planned), None)
            return _leg(start[0], start[1], end, leg.walk_min) if start and end else None
        if found := await self._get("v5/trip", parse, tripId=leg.trip_id):
            return found
        # ID рейсов меняются, когда сервис обновляет расписание: ищем ту же поездку заново
        for legs in await self.plan(leg.origin_id, leg.destination_id, leg.dep.planned):
            if len(legs) == 1 and legs[0].line == leg.line and legs[0].dep.planned == leg.dep.planned:
                return replace(legs[0], walk_min=leg.walk_min)
        return None


def _time(raw: str | None) -> datetime | None:
    return datetime.fromisoformat(raw).astimezone(BERLIN) if raw else None


def _leg(raw: dict, start: dict, end: dict, walk_min: int) -> Leg:
    live = raw.get("realTime")
    line = raw.get("displayName") or raw.get("routeShortName") or raw["mode"]
    return Leg(line.split(" (")[0],  # "RB41 (24731)" → "RB41"
               start["name"], start["stopId"], end["name"], end["stopId"],
               StopTime(_time(start["scheduledDeparture"]), _time(start["departure"]) if live else None),
               StopTime(_time(end["scheduledArrival"]), _time(end["arrival"]) if live else None),
               raw["tripId"], walk_min,
               any(x.get("cancelled") for x in (raw, start, end)))


def _rides(raw_legs: list[dict]) -> list[Leg]:
    rides, walk = [], 0
    for raw in raw_legs:
        if raw["mode"] == "WALK":
            walk += raw["duration"] // 60
        else:
            rides.append(_leg(raw, raw["from"], raw["to"], walk))
            walk = 0
    return rides
