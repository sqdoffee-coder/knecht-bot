"""Все строки для пользователя (русский) и функции форматирования."""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from pendler.domain.alerts import AlertKind
from pendler.models import BERLIN, Leg, Route, Termin

if TYPE_CHECKING:
    from pendler.services import Summary

ASK_WEEK = "Как планируешь следующую неделю? Отметь офисные дни."
REMIND_WEEK = "Напоминаю: неделя ещё не заполнена."
WEEK_COPIED = "Неделю не отметил, скопировал прошлую. Поправить можно в приложении."
WEEK_EMPTY = "Неделю не отметил, а прошлая пустая. Сводок не будет, пока не отметишь дни."
WEEK_SAVED = "Неделя сохранена."
WEATHER_UNAVAILABLE = "Погода сейчас недоступна."
TERMIN_FORMAT = "Термин записывай одной строкой, например: 14.01 15:30 Зубной"
WELCOME = ("Привет! Перед офисным днём и утром пришлю погоду и что надеть. Отметь дни кнопкой «Моя неделя».\n"
           "В «Маршрутах» добавь поездку, и я напишу, если что-то отменят.\n" + TERMIN_FORMAT)
HINT = "Не понял. " + TERMIN_FORMAT
TERMIN_PAST = "Это время уже прошло, не записал."
NO_TERMINE = "Терминов нет. " + TERMIN_FORMAT
RAIN_OUT = "Перед выходом: ожидается дождь, вероятность {prob}%. Возьми зонт."
RAIN_HOME = "Перед дорогой домой: ожидается дождь, вероятность {prob}%."
MONITORING_DOWN = "мониторинг: Prometheus не отвечает, за сервером не слежу"

ROUTES_SOURCE = "Расписания: https://transitous.org/sources/"
NO_ROUTES = "Маршрутов пока нет. " + ROUTES_SOURCE
ASK_STOP = {"origin": "Откуда? Напиши остановку вместе с городом, например: Berlin Hauptbahnhof",
            "dest": "Куда?"}
PICK_STOP = "Выбери остановку. Если нужной нет, напиши название точнее."
STOP_NOT_FOUND = "Такой остановки не нашёл. Напиши полное название вместе с городом."
ASK_TIME = "Во сколько отправление? Например: 7:00. Возьму первый рейс после этого времени."
ASK_DAYS = "В какие дни? Отметь кнопками и нажми «Готово» или напиши одну дату, например: 14.01"
ROUTE_SAVED = "Записал: {route}.\nСлежу за час до отправления и в пути. Напишу, только если что-то не так."
ROUTE_LOST = "Начни заново: «Маршруты» → «Добавить»."
ROUTES_UNAVAILABLE = "Расписание сейчас недоступно."
ROUTES_DOWN = "Расписание не отвечает уже несколько раз подряд, слежка за маршрутами может молчать."
NO_CONNECTION = "подходящего соединения не нашёл"
REPLACEMENT = "Замена: {connection}. Слежу за ней."
NO_REPLACEMENT = "Замену не нашёл, дальше не слежу. Проверь сам."

_WEEKDAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")


def hhmm(t: datetime) -> str:
    return t.astimezone(BERLIN).strftime("%H:%M")


def format_termin(t: Termin) -> str:
    return f"{_WEEKDAYS[t.at.weekday()]} {t.at:%d.%m %H:%M} {t.text}"


def format_route(r: Route) -> str:
    if r.days == "office":
        days = "в офисные дни"
    elif "-" in r.days:
        days = f"{date.fromisoformat(r.days):%d.%m.%Y}"
    else:
        days = ", ".join(_WEEKDAYS[int(i)] for i in r.days)
    return f"{r.origin} → {r.dest}, {r.at:%H:%M}, {days}"


def _leg_status(leg: Leg) -> str:
    if leg.cancelled:
        return " (отменён)"
    d = leg.dep.delay_min
    return f" (+{d} мин)" if d and d > 0 else ""


def format_connection(legs: list[Leg]) -> str:
    walk = f"пешком {legs[0].walk_min} мин до {legs[0].origin}, " if legs[0].walk_min else ""
    rides = " → ".join(f"{leg.line} {hhmm(leg.dep.planned)}{_leg_status(leg)}" for leg in legs)
    # остановка в конце: дальше иногда ещё пешком
    return f"{walk}{rides}, прибытие {hhmm(legs[-1].arr.effective)} ({legs[-1].destination})"


def format_alert(kind: AlertKind, legs: list[Leg], bad: int | None, delay: int) -> str:
    leg = legs[bad or 0]
    ride = f"{leg.line} {hhmm(leg.dep.planned)} ({leg.origin})"
    return {
        AlertKind.CANCELLED: f"Отменён {ride}.",
        AlertKind.MISSING: f"Не нахожу в расписании {ride}.",
        AlertKind.TRANSFER_BROKEN: f"Не успеваешь пересесть на {ride}.",
        AlertKind.DELAY: f"Опоздание {delay} мин, прибытие около {hhmm(legs[-1].arr.effective)}.",
        AlertKind.BACK_TO_NORMAL: f"Опоздание сократилось, прибытие около {hhmm(legs[-1].arr.effective)}.",
    }[kind]


def format_summary(s: Summary) -> str:
    lines = [f"Сводка на {_WEEKDAYS[s.day.weekday()]} {s.day:%d.%m}"]
    lines.extend(f"Термин: {t.at:%H:%M} {t.text}" for t in s.termine)
    lines.extend(s.routes)
    if s.weather:
        for name, dw in s.weather.items():
            m, d = dw.morning, dw.day
            rain = max(m.rain_prob_max, d.rain_prob_max)
            tail = f", дождь до {rain}%" if rain >= 30 else ""
            lines.append(f"{name}: утром {m.temp_min:.0f}…{m.temp_max:.0f}°, днём до {d.temp_max:.0f}°{tail}")
    if s.outfit:
        lines.append("Что надеть: " + s.outfit)
    lines.extend(s.notes)
    return "\n".join(lines)
