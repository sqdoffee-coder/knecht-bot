from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.dispatcher.event.bases import UNHANDLED

from builders import at
from pendler.bot.handlers import build_router
from pendler.bot.keyboards import main_reply_kb
from pendler.texts import HINT


class RouterEnv:
    def __init__(self, env):
        self.repo = env.repo
        self.router = build_router(env.svc, 42, "https://example.test/app/", clock=lambda: at("16:00"))

    async def send_text(self, text, user=42):
        msg = SimpleNamespace(text=text, caption=None, from_user=SimpleNamespace(id=user), answer=AsyncMock())
        res = await self.router.propagate_event("message", msg)
        if res is UNHANDLED or not msg.answer.await_count:
            return None
        args, kwargs = msg.answer.await_args
        return SimpleNamespace(text=args[0], reply_markup=kwargs.get("reply_markup"))

    async def callback(self, data, user=42):
        message = SimpleNamespace(answer=AsyncMock(), edit_reply_markup=AsyncMock())
        cb = SimpleNamespace(data=data, from_user=SimpleNamespace(id=user), answer=AsyncMock(), message=message)
        await self.router.propagate_event("callback_query", cb)
        return message


@pytest.fixture
def router_env(env):
    return RouterEnv(env)


async def test_foreign_user_ignored(router_env):
    assert await router_env.send_text("17:30", user=7) is None


async def test_garbage_text_hint(router_env):
    assert (await router_env.send_text("привет")).text == HINT


async def test_now_sends_summary(router_env):
    reply = await router_env.send_text("/now")
    assert "Сводка" in reply.text and reply.reply_markup.inline_keyboard[-1][0].web_app


async def test_week_toggle_and_save(router_env):
    msg = await router_env.callback("wk:t:20261221")
    await router_env.callback("wk:save:20261221")
    assert router_env.repo.get_day(date(2026, 12, 21)).office and router_env.repo.get_meta("week_answered:2026-12-21")
    assert msg.edit_reply_markup.await_count == 1


async def test_foreign_callback_ignored(router_env):
    await router_env.callback("wk:t:20261221", user=7)
    assert router_env.repo.get_day(date(2026, 12, 21)) is None


def test_reply_keyboard():
    rows = [[b.text for b in row] for row in main_reply_kb().keyboard]
    assert rows == [["Всё сразу", "Моя неделя"], ["Термины", "Маршруты"]]
    assert not any(b.web_app for row in main_reply_kb().keyboard for b in row)
