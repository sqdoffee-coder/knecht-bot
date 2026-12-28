"""Domänen-Modelle: Fahrten, Routen, Termine und Einstellungen."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")


@dataclass(frozen=True)
class StopTime:
    planned: datetime
    realtime: datetime | None

    @property
    def delay_min(self) -> int | None:
        if self.realtime is None:
            return None
        return round((self.realtime - self.planned).total_seconds() / 60)

    @property
    def effective(self) -> datetime:
        return self.realtime if self.realtime is not None else self.planned


@dataclass(frozen=True)
class Leg:
    line: str
    origin: str
    origin_id: str
    destination: str
    destination_id: str
    dep: StopTime
    arr: StopTime
    trip_id: str
    walk_min: int = 0  # пешком до посадки
    cancelled: bool = False

    @classmethod
    def from_json(cls, d: dict) -> Leg:
        def stop(raw: dict) -> StopTime:
            return StopTime(*(datetime.fromisoformat(raw[k]) if raw[k] else None for k in ("planned", "realtime")))
        return cls(**{**d, "dep": stop(d["dep"]), "arr": stop(d["arr"])})


@dataclass(frozen=True)
class Route:
    id: int
    origin_id: str
    origin: str
    dest_id: str
    dest: str
    at: time  # отправление не раньше
    days: str  # "office" | дни недели "024" | дата "2027-01-14"

    def active(self, d: date, office: bool) -> bool:
        if self.days == "office":
            return office
        return self.days == d.isoformat() if "-" in self.days else str(d.weekday()) in self.days

    def expired(self, today: date) -> bool:
        return "-" in self.days and self.days < today.isoformat()


@dataclass
class DayPlan:
    day: date
    office: bool


@dataclass(frozen=True)
class Termin:
    id: int
    at: datetime
    text: str


# Название → [широта, долгота]; первая точка — дом, последняя — работа
DEFAULT_WEATHER_POINTS = json.loads(os.environ.get("WEATHER_POINTS") or '{"Берлин": [52.52, 13.41]}')


@dataclass
class Settings:
    summary_time: time = time(6, 0)
    sunday_ask_time: time = time(18, 0)
    sunday_reminder_time: time = time(21, 0)
    default_out_time: time = time(7, 0)
    default_home_time: time = time(17, 0)
    evening_time: time | None = time(21, 0)  # None = выключена
    termin_lead_min: int = 60
    delay_threshold_min: int = 10
    weather_points: dict[str, list[float]] = field(default_factory=lambda: dict(DEFAULT_WEATHER_POINTS))

    def to_json(self) -> str:
        return json.dumps(asdict(self), default=str, ensure_ascii=False)

    @classmethod
    def from_json(cls, raw: str) -> Settings:
        saved = json.loads(raw)
        d = {f.name: saved[f.name] for f in fields(cls) if f.name in saved}
        return cls(**{k: time.fromisoformat(v) if k.endswith("_time") and v else v for k, v in d.items()})
