"""Сборка и запуск: бот (long polling) + Mini App/API (aiohttp) + планировщик. `python -m pendler.main [--dev]`."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import signal
from pathlib import Path

import aiohttp
from aiogram import Bot, Dispatcher
from aiogram.types import MenuButtonWebApp, WebAppInfo
from aiohttp import web
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from pendler.bot.handlers import build_router
from pendler.bot.keyboards import message_kb
from pendler.config import Config, load_config
from pendler.domain.outfit import RulesAdvisor
from pendler.models import BERLIN
from pendler.providers.prometheus import PrometheusClient
from pendler.providers.transitous import TransitousClient
from pendler.providers.weather import OpenMeteoClient
from pendler.scheduler import Jobs, schedule
from pendler.services import OutMessage, Pendler
from pendler.storage import Repo
from pendler.web.api import make_app

STATIC = Path(__file__).resolve().parent / "web" / "static"
log = logging.getLogger("pendler")


def dev_config(env=os.environ) -> Config:
    return Config(bot_token=env.get("BOT_TOKEN", ""), allowed_user_id=int(env.get("ALLOWED_USER_ID", "0")),
                  db_path=Path(env.get("DB_PATH", "pendler-dev.db")), web_port=int(env.get("WEB_PORT", "8085")))


async def run(config: Config, dev: bool = False) -> None:
    webapp_url = os.environ.get("WEBAPP_URL") or None
    repo = Repo(config.db_path)
    async with aiohttp.ClientSession() as session:
        transit = TransitousClient(session, os.environ.get("CONTACT_URL") or "prototype")
        svc = Pendler(repo, transit, OpenMeteoClient(session), RulesAdvisor())
        bot = Bot(config.bot_token) if config.bot_token else None

        async def send(m: OutMessage) -> None:
            if bot is None:
                log.info("would send: %s", m.text)
                return
            kb = message_kb(m.buttons, webapp_url) if (m.buttons or webapp_url) else None
            await bot.send_message(config.allowed_user_id, m.text, reply_markup=kb, disable_notification=m.silent)

        scheduler = AsyncIOScheduler(timezone=BERLIN)
        prom_url = os.environ.get("PROMETHEUS_URL")
        jobs = Jobs(svc, repo, send, prom=PrometheusClient(session, prom_url) if prom_url else None)
        schedule(scheduler, jobs, repo.get_settings())
        scheduler.start()

        app = make_app(svc, repo, config.bot_token, config.allowed_user_id, STATIC,
                       lambda: schedule(scheduler, jobs, repo.get_settings()), dev=dev)
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", config.web_port).start()
        log.info("web on :%s, bot %s", config.web_port, "on" if bot else "off")

        polling = None
        if bot:
            dp = Dispatcher()
            dp.include_router(build_router(svc, config.allowed_user_id, webapp_url))
            if webapp_url:
                await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(
                    text="Приложение", web_app=WebAppInfo(url=webapp_url)))
            polling = asyncio.create_task(dp.start_polling(bot, handle_signals=False))

        stop = asyncio.Event()
        for sig in (signal.SIGTERM, signal.SIGINT):
            with contextlib.suppress(NotImplementedError):  # Windows: только Ctrl+C через KeyboardInterrupt
                asyncio.get_running_loop().add_signal_handler(sig, stop.set)
        try:
            await stop.wait()
        finally:
            if polling:
                polling.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await polling
            scheduler.shutdown(wait=False)
            await runner.cleanup()
            if bot:
                await bot.session.close()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--dev", action="store_true")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("apscheduler").setLevel(logging.WARNING)  # иначе строка в минуту
    config = dev_config() if args.dev else load_config()
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run(config, dev=args.dev))


if __name__ == "__main__":
    main()
