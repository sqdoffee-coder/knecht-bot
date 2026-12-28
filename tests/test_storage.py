"""Тесты SQLite-хранилища: настройки, дни недели, meta."""

from datetime import date

from pendler.models import DayPlan, Settings
from pendler.storage import Repo


def test_repo_roundtrip(tmp_path):
    r = Repo(tmp_path / "t.db")
    assert r.get_settings() == Settings()
    r.save_settings(Settings(delay_threshold_min=7))
    assert r.get_settings().delay_threshold_min == 7
    p = DayPlan(date(2026, 12, 21), True)
    r.save_day(p)
    assert r.get_day(p.day) == p and r.get_week(p.day) == {p.day: p}
    r.set_meta("k", "v")
    assert r.get_meta("k") == "v"
