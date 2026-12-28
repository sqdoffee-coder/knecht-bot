"""Общие фикстуры pytest-сессии."""

from dataclasses import dataclass
from datetime import date, timedelta

import pytest
from aioresponses import aioresponses as _aioresponses

from builders import at
from fakes import FakeTransit, FakeWeather
from pendler.domain.outfit import RulesAdvisor
from pendler.providers.weather import WeatherHour
from pendler.services import Pendler
from pendler.storage import Repo

D = date(2026, 12, 18)


@pytest.fixture
def aioresponses():
    """Мок aiohttp-запросов как контекст-менеджер (плагин не регистрируется сам)."""
    with _aioresponses() as m:
        yield m


def weather_hours():
    start = at("00:00")
    return [WeatherHour(start + timedelta(hours=h), 3.0, 0.0, 20, 0.0, 12.0, 0.0, 0.0) for h in range(48)]


@dataclass
class Env:
    repo: Repo
    transit: FakeTransit
    weather: FakeWeather
    svc: Pendler


@pytest.fixture
def env(tmp_path):
    repo, transit, weather = Repo(tmp_path / "t.db"), FakeTransit(), FakeWeather(weather_hours())
    return Env(repo, transit, weather, Pendler(repo, transit, weather, RulesAdvisor()))
