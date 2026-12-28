from datetime import timedelta

from builders import dt
from pendler.models import Settings, StopTime


def test_stoptime_delay_and_missing_realtime():
    p = dt("2026-12-18 23:58")
    assert StopTime(p, p + timedelta(minutes=6)).delay_min == 6
    st = StopTime(p, None)
    assert st.delay_min is None and st.effective == p


def test_settings_json_roundtrip():
    s = Settings(evening_time=None, weather_points={"Ort": [1.0, 2.0]})
    assert Settings.from_json(s.to_json()) == s
    assert Settings.from_json('{"summary_time": "06:10:00", "buffer_min": 5}').summary_time.minute == 10  # старые поля
