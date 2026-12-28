"""aiogram Router: команды, свободный текст и callback'и. Чужие пользователи молча игнорируются."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta

from aiogram import F, Router
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, LinkPreviewOptions, Message

from pendler.bot.keyboards import (BTN_ALL, BTN_ROUTES, BTN_TERMINE, BTN_WEEK, days_kb, main_reply_kb, message_kb,
                                   routes_kb, stops_kb, termine_kb, week_kb)
from pendler.domain.termin import parse_termin
from pendler.domain.timeparse import parse_time_text
from pendler.domain.week import planning_monday, week_monday
from pendler.models import BERLIN
from pendler.providers.transitous import TransitousError
from pendler.services import Pendler
from pendler.texts import (ASK_DAYS, ASK_STOP, ASK_TIME, HINT, NO_ROUTES, NO_TERMINE, PICK_STOP, ROUTE_LOST,
                           ROUTE_SAVED, ROUTES_SOURCE, ROUTES_UNAVAILABLE, STOP_NOT_FOUND, TERMIN_FORMAT, TERMIN_PAST,
                           WEEK_SAVED, WELCOME, format_route, format_summary, format_termin)

_NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


def _parse_d(s: str) -> date:
    return datetime.strptime(s, "%Y%m%d").date()


def build_router(svc: Pendler, allowed_user_id: int, webapp_url: str | None,
                 clock: Callable[[], datetime] = lambda: datetime.now(BERLIN)) -> Router:
    router = Router(name="pendler")
    router.message.filter(F.from_user.id == allowed_user_id)
    router.callback_query.filter(F.from_user.id == allowed_user_id)

    @router.message(F.text.regexp(r"^/start"))
    async def start(message: Message) -> None:
        await message.answer(WELCOME, reply_markup=main_reply_kb())

    @router.message(F.text.regexp(r"^/now") | (F.text == BTN_ALL))
    async def now(message: Message) -> None:
        await message.answer(format_summary(await svc.summary(clock().date())), reply_markup=message_kb([], webapp_url))

    @router.message(F.text.regexp(r"^/week") | (F.text == BTN_WEEK))
    async def week(message: Message) -> None:
        monday = planning_monday(clock().date())
        await message.answer("Неделя:", reply_markup=week_kb(svc.repo.get_week(monday), monday))

    # --- термины ---------------------------------------------------------------

    def termine_view() -> tuple[str, InlineKeyboardMarkup | None]:
        termine = svc.repo.get_termine(clock())[:20]  # shortcut: ближайшие 20, листать не нужно
        if not termine:
            return NO_TERMINE, None
        return "\n".join([*map(format_termin, termine), "", TERMIN_FORMAT]), termine_kb(termine)

    @router.message(F.text == BTN_TERMINE)
    async def termine(message: Message) -> None:
        text, kb = termine_view()
        await message.answer(text, reply_markup=kb)

    @router.callback_query(F.data.startswith("tm:del:"))
    async def termin_delete(cb: CallbackQuery) -> None:
        svc.repo.delete_termin(int(cb.data[7:]))
        text, kb = termine_view()
        await cb.answer("Удалил")
        await cb.message.edit_text(text, reply_markup=kb)

    # --- маршруты --------------------------------------------------------------

    draft: dict = {}  # маршрут, который сейчас вводят: пользователь один, после рестарта начнёт заново

    def routes_view() -> tuple[str, InlineKeyboardMarkup]:
        routes = svc.repo.get_routes()
        text = "\n".join([*map(format_route, routes), "", ROUTES_SOURCE]) if routes else NO_ROUTES
        return text, routes_kb(routes)

    @router.message(F.text == BTN_ROUTES)
    async def routes(message: Message) -> None:
        draft.clear()
        text, kb = routes_view()
        await message.answer(text, reply_markup=kb, link_preview_options=_NO_PREVIEW)

    @router.callback_query(F.data.startswith("rt:del:"))
    async def route_delete(cb: CallbackQuery) -> None:
        svc.repo.delete_route(int(cb.data[7:]))
        text, kb = routes_view()
        await cb.answer("Удалил")
        await cb.message.edit_text(text, reply_markup=kb, link_preview_options=_NO_PREVIEW)

    @router.callback_query(F.data == "rt:add")
    async def route_add(cb: CallbackQuery) -> None:
        draft.clear()
        draft["step"] = "origin"
        await cb.answer()
        await cb.message.answer(ASK_STOP["origin"])

    @router.callback_query(F.data.startswith("rt:stop:"))
    async def route_stop(cb: CallbackQuery) -> None:
        found, i = draft.pop("found", []), int(cb.data[8:])
        if i >= len(found):
            await cb.answer(ROUTE_LOST)
            return
        draft[draft["step"]] = found[i]
        draft["step"] = "dest" if draft["step"] == "origin" else "at"
        await cb.answer()
        await cb.message.answer(f"{found[i][1]}. {ASK_STOP.get(draft['step'], ASK_TIME)}")

    @router.callback_query(F.data.startswith("rt:day:"))
    async def route_day(cb: CallbackQuery) -> None:
        if draft.get("step") != "days":
            await cb.answer(ROUTE_LOST)
            return
        draft["days"] = "".join(sorted(set(draft["days"]) ^ {cb.data[7:]}))
        await cb.answer()
        await cb.message.edit_reply_markup(reply_markup=days_kb(draft["days"]))

    @router.callback_query(F.data.in_({"rt:office", "rt:done"}))
    async def route_done(cb: CallbackQuery) -> None:
        if draft.get("step") != "days":
            await cb.answer(ROUTE_LOST)
            return
        days = "office" if cb.data == "rt:office" else draft["days"]
        await cb.answer("" if days else "Отметь хотя бы один день")
        if days:
            await route_save(cb.message, days)

    async def route_save(message: Message, days: str) -> None:
        svc.repo.add_route(*draft["origin"], *draft["dest"], draft["at"], days)
        draft.clear()
        await message.answer(ROUTE_SAVED.format(route=format_route(svc.repo.get_routes()[-1])))

    async def route_input(message: Message) -> None:
        if draft["step"] in ASK_STOP:
            try:
                found = await svc.transit.stops(message.text[:100])
            except TransitousError:
                await message.answer(ROUTES_UNAVAILABLE)
                return
            draft["found"] = found
            await message.answer(PICK_STOP if found else STOP_NOT_FOUND, reply_markup=stops_kb(found) if found else None)
        elif draft["step"] == "at":
            if (at := parse_time_text(message.text)) is None:
                await message.answer(ASK_TIME)
                return
            draft.update(step="days", at=at, days="")
            await message.answer(ASK_DAYS, reply_markup=days_kb(""))
        elif one := parse_termin(f"{message.text} 23:59 x", clock()):  # дата в том же формате, что у термина
            await route_save(message, one[0].date().isoformat())
        else:
            await message.answer(ASK_DAYS, reply_markup=days_kb(draft["days"]))

    @router.message(F.text)
    async def free_text(message: Message) -> None:
        if termin := parse_termin(message.text, clock()):
            at, text = termin
            if at <= clock():
                await message.answer(TERMIN_PAST)
                return
            lead = svc.repo.get_settings().termin_lead_min
            soon = at - clock() <= timedelta(minutes=lead)  # напоминать уже поздно
            svc.repo.add_termin(at, text, reminded=soon)
            await message.answer(f"Записал: {at:%d.%m.%Y %H:%M} {text}." + ("" if soon else f" Напомню за {lead} мин."))
        elif draft:
            await route_input(message)
        else:
            await message.answer(HINT)

    # --- неделя ----------------------------------------------------------------

    @router.callback_query(F.data.startswith("wk:t:"))
    async def week_toggle(cb: CallbackQuery) -> None:
        d = _parse_d(cb.data[5:])
        plan = svc.repo.get_day(d)
        svc.set_day(d, not (plan and plan.office))
        monday = week_monday(d)
        await cb.answer()
        await cb.message.edit_reply_markup(reply_markup=week_kb(svc.repo.get_week(monday), monday))

    @router.callback_query(F.data.startswith("wk:save:"))
    async def week_save(cb: CallbackQuery) -> None:
        monday = _parse_d(cb.data[8:])
        svc.repo.set_meta(f"week_answered:{monday.isoformat()}", "1")
        await cb.answer()
        await cb.message.answer(WEEK_SAVED)

    return router
