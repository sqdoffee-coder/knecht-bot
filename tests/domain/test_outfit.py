"""Правила одежды: база по полосе ощущаемой температуры + модификаторы."""

from pendler.domain.outfit import DayWeather, RulesAdvisor, WeatherSummary


def ws(feels: float, temp: float | None = None, rain: int = 0, rain_mm: float = 0.0,
       wind: float = 0.0, snow: bool = False, uv: float = 0.0) -> WeatherSummary:
    t = feels if temp is None else temp
    return WeatherSummary(
        temp_min=t, temp_max=t,
        feels_min=feels, feels_max=feels,
        rain_prob_max=rain, rain_mm_max=rain_mm,
        wind_max=wind, snow=snow, uv_max=uv,
        rain_from=None, rain_to=None,
    )


def test_cold_rain_office():
    txt = RulesAdvisor().advise(DayWeather(ws(feels=-1, rain=70), ws(feels=4, rain=70)), "office")
    assert "зонт" in txt and "куртк" in txt


def test_warm_walk_no_umbrella():
    txt = RulesAdvisor().advise(DayWeather(ws(feels=22, rain=0), ws(feels=26, rain=0, uv=7)), "walk")
    assert "зонт" not in txt and ("кепк" in txt or "солнц" in txt)


def test_layers_on_big_swing():
    assert "слоями" in RulesAdvisor().advise(DayWeather(ws(feels=2), ws(feels=14)), "office")


def test_snow_shoes():
    assert "обув" in RulesAdvisor().advise(DayWeather(ws(feels=-3, snow=True), ws(feels=-1)), "office")


def test_advice_is_short():
    assert len(RulesAdvisor().advise(DayWeather(ws(feels=8), ws(feels=12)), "office")) <= 200