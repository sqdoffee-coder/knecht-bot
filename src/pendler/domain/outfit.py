"""Правила одежды: база по полосе ощущаемой температуры + модификаторы."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

import yaml

from pendler.providers.weather import WeatherSummary

_RULES_PATH = Path(__file__).resolve().parent / "outfit_rules.yaml"


@dataclass(frozen=True)
class DayWeather:
    morning: WeatherSummary
    day: WeatherSummary


class OutfitAdvisor(Protocol):
    def advise(self, weather: DayWeather, context: Literal["office", "walk"]) -> str: ...


class RulesAdvisor:
    """Совет по одежде из YAML: полоса по feels_min + модификаторы."""

    def __init__(self, rules_path: Path = _RULES_PATH) -> None:
        self._rules = yaml.safe_load(rules_path.read_text(encoding="utf-8"))

    def advise(self, weather: DayWeather, context: Literal["office", "walk"]) -> str:
        parts = [self._base(weather.morning.feels_min, context)]
        parts.extend(self._modifiers(weather))
        return " ".join(parts)

    def _base(self, feels_min: float, context: str) -> str:
        for band in self._rules["bands"]:
            if feels_min <= band["max_feels"]:
                return band[context]
        return self._rules["bands"][-1][context]

    def _modifiers(self, w: DayWeather) -> list[str]:
        mods = self._rules["modifiers"]
        rain = mods["rain"]
        out: list[str] = []
        if (max(w.morning.rain_prob_max, w.day.rain_prob_max) >= rain["rain_prob"]
                or max(w.morning.rain_mm_max, w.day.rain_mm_max) >= rain["rain_mm"]):
            out.append(rain["text"])
        if max(w.morning.wind_max, w.day.wind_max) >= mods["wind"]["wind_kmh"]:
            out.append(mods["wind"]["text"])
        if w.morning.snow or w.day.snow:
            out.append(mods["snow"]["text"])
        if w.day.feels_max - w.morning.feels_min >= mods["swing"]["swing"]:
            out.append(mods["swing"]["text"])
        if w.day.uv_max >= mods["uv"]["uv"]:
            out.append(mods["uv"]["text"])
        return out