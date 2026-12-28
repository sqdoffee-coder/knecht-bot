"""Клиент Open-Meteo: часовые данные и агрегация часов в WeatherSummary."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time

import aiohttp

from pendler.models import BERLIN

_API_URL = "https://api.open-meteo.com/v1/forecast"
_HOURLY_FIELDS = (
    "temperature_2m",
    "apparent_temperature",
    "precipitation_probability",
    "precipitation",
    "wind_speed_10m",
    "snowfall",
    "uv_index",
)


class WeatherError(Exception):
    """Погодный сервис недоступен или ответил некорректно."""


@dataclass(frozen=True)
class WeatherHour:
    at: datetime
    temp: float
    feels: float
    rain_prob: int
    rain_mm: float
    wind_kmh: float
    snow_cm: float
    uv: float


@dataclass(frozen=True)
class WeatherSummary:
    temp_min: float
    temp_max: float
    feels_min: float
    feels_max: float
    rain_prob_max: int
    rain_mm_max: float
    wind_max: float
    snow: bool
    uv_max: float
    rain_from: time | None
    rain_to: time | None


class OpenMeteoClient:
    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session

    async def hourly(self, lat: float, lon: float) -> list[WeatherHour]:
        params = {
            "hourly": ",".join(_HOURLY_FIELDS),
            "timezone": "Europe/Berlin",
            "forecast_days": 2,
            "latitude": lat,
            "longitude": lon,
        }
        try:
            async with self._session.get(_API_URL, params=params) as resp:
                resp.raise_for_status()
                data = await resp.json()
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise WeatherError(f"Open-Meteo недоступен: {exc}") from exc
        try:
            return _parse_hours(data)
        except (KeyError, TypeError, ValueError) as exc:
            raise WeatherError(f"Некорректный ответ Open-Meteo: {exc}") from exc


def _parse_hours(data: dict) -> list[WeatherHour]:
    hourly = data["hourly"]
    cols = {
        name: hourly[name]
        for name in (
            "temperature_2m",
            "apparent_temperature",
            "precipitation_probability",
            "precipitation",
            "wind_speed_10m",
            "snowfall",
            "uv_index",
        )
    }
    hours: list[WeatherHour] = []
    for i, t in enumerate(hourly["time"]):
        hours.append(WeatherHour(
            at=datetime.fromisoformat(t).replace(tzinfo=BERLIN),
            temp=float(cols["temperature_2m"][i] or 0.0),
            feels=float(cols["apparent_temperature"][i] or 0.0),
            rain_prob=int(cols["precipitation_probability"][i] or 0),
            rain_mm=float(cols["precipitation"][i] or 0.0),
            wind_kmh=float(cols["wind_speed_10m"][i] or 0.0),
            snow_cm=float(cols["snowfall"][i] or 0.0),
            uv=float(cols["uv_index"][i] or 0.0),
        ))
    return hours


def summarize(hours: list[WeatherHour], start: datetime, end: datetime) -> WeatherSummary:
    """Агрегация часов в окне [start, end): экстремумы, снег и окно дождя."""
    window = [h for h in hours if start <= h.at < end]
    if not window:
        raise ValueError("Нет часов в заданном окне")
    rain_hours = [h for h in window if h.rain_prob >= 50 or h.rain_mm >= 0.5]
    return WeatherSummary(
        temp_min=min(h.temp for h in window),
        temp_max=max(h.temp for h in window),
        feels_min=min(h.feels for h in window),
        feels_max=max(h.feels for h in window),
        rain_prob_max=max(h.rain_prob for h in window),
        rain_mm_max=max(h.rain_mm for h in window),
        wind_max=max(h.wind_kmh for h in window),
        snow=any(h.snow_cm > 0 for h in window),
        uv_max=max(h.uv for h in window),
        rain_from=rain_hours[0].at.time() if rain_hours else None,
        rain_to=rain_hours[-1].at.time() if rain_hours else None,
    )