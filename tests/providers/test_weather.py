"""Клиент Open-Meteo: парсинг фикстуры и агрегация часов в WeatherSummary."""

import json
import re
from datetime import time
from pathlib import Path

import aiohttp
import pytest

from builders import dt
from pendler.providers.weather import (
    OpenMeteoClient,
    WeatherError,
    WeatherHour,
    summarize,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
API_RE = re.compile(r"https://api\.open-meteo\.com/.*")


def load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def at(hhmm: str):
    return dt(f"2026-12-17 {hhmm}")


def hours_with_rain_8_to_11() -> list[WeatherHour]:
    hours = []
    for h in range(24):
        rainy = 8 <= h <= 11
        hours.append(WeatherHour(
            at=dt(f"2026-12-17 {h:02d}:00"),
            temp=1.5,
            feels=0.5,
            rain_prob=70 if rainy else 10,
            rain_mm=1.2 if rainy else 0.0,
            wind_kmh=12.0,
            snow_cm=0.0,
            uv=0.0,
        ))
    return hours


async def test_hourly_parses_fixture(aioresponses):
    aioresponses.get(API_RE, payload=load("weather/forecast.json"))
    async with aiohttp.ClientSession() as session:
        hours = await OpenMeteoClient(session).hourly(50.364, 8.739)
    assert len(hours) == 48 and hours[0].at.tzinfo is not None
    assert all(isinstance(h.temp, float) for h in hours)


async def test_http_error_raises_weather_error(aioresponses):
    aioresponses.get(API_RE, status=500)
    async with aiohttp.ClientSession() as session:
        with pytest.raises(WeatherError):
            await OpenMeteoClient(session).hourly(50.364, 8.739)


def test_summarize_rain_window():
    s = summarize(hours_with_rain_8_to_11(), at("06:00"), at("18:00"))
    assert s.rain_from == time(8) and s.rain_to == time(11) and s.rain_prob_max >= 50


def test_summarize_ignores_hours_outside_window():
    s = summarize(hours_with_rain_8_to_11(), at("12:00"), at("18:00"))
    assert s.rain_from is None and s.rain_to is None
    assert s.temp_min == 1.5 and s.temp_max == 1.5
