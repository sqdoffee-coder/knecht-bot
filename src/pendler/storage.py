"""SQLite-хранилище: настройки, план недели, термины, маршруты, meta-ключи."""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, time, timedelta
from pathlib import Path

from pendler.models import BERLIN, DayPlan, Route, Settings, Termin

_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    id   INTEGER PRIMARY KEY CHECK (id = 1),
    json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS days (
    day  TEXT PRIMARY KEY,
    json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS termine (
    id       INTEGER PRIMARY KEY,
    at       TEXT NOT NULL,  -- местное время без зоны: так строки сортируются
    text     TEXT NOT NULL,
    reminded INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS routes (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,  -- id не повторяются: по ним ключи состояния в meta
    origin_id TEXT NOT NULL,
    origin    TEXT NOT NULL,
    dest_id   TEXT NOT NULL,
    dest      TEXT NOT NULL,
    at        TEXT NOT NULL,
    days      TEXT NOT NULL
);
"""

_UPSERT = "ON CONFLICT({}) DO UPDATE SET {} = excluded.{}"


class Repo:
    """Одна база на всё: settings (1 строка), days, termine, routes, meta."""

    def __init__(self, path: Path):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.executescript(_SCHEMA)

    def get_settings(self) -> Settings:
        row = self._db.execute("SELECT json FROM settings WHERE id = 1").fetchone()
        if row is None:
            return Settings()
        return Settings.from_json(row[0])

    def save_settings(self, s: Settings) -> None:
        self._db.execute(
            f"INSERT INTO settings (id, json) VALUES (1, ?) {_UPSERT.format('id', 'json', 'json')}",
            (s.to_json(),),
        )
        self._db.commit()

    def get_day(self, d: date) -> DayPlan | None:
        row = self._db.execute("SELECT json FROM days WHERE day = ?", (d.isoformat(),)).fetchone()
        return DayPlan(d, json.loads(row[0])["office"]) if row else None

    def save_day(self, p: DayPlan) -> None:
        self._db.execute(
            f"INSERT INTO days (day, json) VALUES (?, ?) {_UPSERT.format('day', 'json', 'json')}",
            (p.day.isoformat(), json.dumps({"office": p.office})),
        )
        self._db.commit()

    def get_week(self, monday: date) -> dict[date, DayPlan]:
        start = monday.isoformat()
        end = (monday + timedelta(days=6)).isoformat()
        rows = self._db.execute(
            "SELECT day, json FROM days WHERE day >= ? AND day <= ? ORDER BY day",
            (start, end),
        ).fetchall()
        return {(d := date.fromisoformat(day)): DayPlan(d, json.loads(raw)["office"]) for day, raw in rows}

    def get_meta(self, key: str) -> str | None:
        row = self._db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self._db.execute(
            f"INSERT INTO meta (key, value) VALUES (?, ?) {_UPSERT.format('key', 'value', 'value')}",
            (key, value),
        )
        self._db.commit()

    def add_termin(self, at: datetime, text: str, reminded: bool = False) -> None:
        self._db.execute("INSERT INTO termine (at, text, reminded) VALUES (?, ?, ?)", (_local(at), text, reminded))
        self._db.commit()

    def get_termine(self, start: datetime, end: datetime | None = None, unreminded: bool = False) -> list[Termin]:
        """Термины в [start, end), по времени."""
        rows = self._db.execute(
            "SELECT id, at, text FROM termine WHERE at >= ? AND at < ? AND reminded <= ? ORDER BY at",
            (_local(start), _local(end) if end else "9999", 0 if unreminded else 1),
        ).fetchall()
        return [Termin(i, datetime.fromisoformat(at).replace(tzinfo=BERLIN), text) for i, at, text in rows]

    def mark_reminded(self, termin_id: int) -> None:
        self._db.execute("UPDATE termine SET reminded = 1 WHERE id = ?", (termin_id,))
        self._db.commit()

    def delete_termin(self, termin_id: int) -> None:
        self._db.execute("DELETE FROM termine WHERE id = ?", (termin_id,))
        self._db.commit()

    def add_route(self, origin_id: str, origin: str, dest_id: str, dest: str, at: time, days: str) -> None:
        self._db.execute("INSERT INTO routes (origin_id, origin, dest_id, dest, at, days) VALUES (?, ?, ?, ?, ?, ?)",
                         (origin_id, origin, dest_id, dest, at.isoformat(), days))
        self._db.commit()

    def get_routes(self) -> list[Route]:
        rows = self._db.execute("SELECT id, origin_id, origin, dest_id, dest, at, days FROM routes ORDER BY id")
        return [Route(*r[:5], time.fromisoformat(r[5]), r[6]) for r in rows]

    def delete_route(self, route_id: int) -> None:
        self._db.execute("DELETE FROM routes WHERE id = ?", (route_id,))
        self._db.commit()


def _local(t: datetime) -> str:
    return t.astimezone(BERLIN).strftime("%Y-%m-%dT%H:%M")
