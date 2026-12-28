"""Inline- и reply-клавиатуры. callback_data всегда ≤ 64 байт."""

from __future__ import annotations

from datetime import date, timedelta

from aiogram.types import (InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup,
                           WebAppInfo)

from pendler.models import DayPlan, Route, Termin
from pendler.texts import format_route, format_termin

BTN_ALL = "Всё сразу"
BTN_WEEK = "Моя неделя"
BTN_TERMINE = "Термины"
BTN_ROUTES = "Маршруты"
BTN_APP = "Открыть приложение"
_DAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")


def _button(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text[:60], callback_data=data)


def week_kb(plans: dict[date, DayPlan], monday: date) -> InlineKeyboardMarkup:
    rows = []
    for i in range(7):
        d = monday + timedelta(days=i)
        office = bool(plans.get(d) and plans[d].office)
        rows.append([_button(f"{_DAYS[i]} {d:%d.%m}: {'офис' if office else 'дома'}", f"wk:t:{d:%Y%m%d}")])
    rows.append([_button("Сохранить", f"wk:save:{monday:%Y%m%d}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def termine_kb(termine: list[Termin]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_button(f"Удалить: {format_termin(t)}", f"tm:del:{t.id}")] for t in termine])


def routes_kb(routes: list[Route]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_button("Добавить", "rt:add")],
        *([_button(f"Удалить: {format_route(r)}", f"rt:del:{r.id}")] for r in routes)])


def stops_kb(stops: list[tuple[str, str]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_button(name, f"rt:stop:{i}")] for i, (_, name) in enumerate(stops)])


def days_kb(chosen: str) -> InlineKeyboardMarkup:
    days = [_button(("✓ " if str(i) in chosen else "") + name, f"rt:day:{i}") for i, name in enumerate(_DAYS)]
    return InlineKeyboardMarkup(inline_keyboard=[
        [_button("В офисные дни", "rt:office")], days[:4], days[4:], [_button("Готово", "rt:done")]])


def message_kb(buttons: list[tuple[str, str]], webapp_url: str | None = None) -> InlineKeyboardMarkup:
    rows = [[_button(label, data)] for label, data in buttons]
    if webapp_url:
        rows.append([InlineKeyboardButton(text=BTN_APP, web_app=WebAppInfo(url=webapp_url))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def main_reply_kb() -> ReplyKeyboardMarkup:
    # Без кнопки Mini App: из reply-клавиатуры Telegram отдаёт пустой initData, и API ответит 401
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=t) for t in row]
                                         for row in ((BTN_ALL, BTN_WEEK), (BTN_TERMINE, BTN_ROUTES))],
                               resize_keyboard=True)
