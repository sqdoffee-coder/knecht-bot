"""Task 11: статическая Mini App (index.html + app.js + app.css).

Самодостаточно: отдаём каталог статик пакета напрямую (JSON API из Task 9
ещё не существует). Проверки из плана: GET / -> 200 и index.html отдаётся;
в фронтенде есть относительные fetch("api/...") и НЕТ абсолютных путей "/api.
Сеть не дёргаем: сервер поднимается на 127.0.0.1 с случайным портом.
"""

from pathlib import Path

import aiohttp
from aiohttp import web

STATIC = Path(__file__).resolve().parents[2] / "src" / "pendler" / "web" / "static"


def _make_app() -> web.Application:
    """Мини-сервер как у Task 9: GET / -> index.html, /static/* -> файлы."""
    app = web.Application()

    async def index(_request: web.Request) -> web.FileResponse:
        return web.FileResponse(STATIC / "index.html")

    async def asset(request: web.Request) -> web.FileResponse:
        return web.FileResponse(STATIC / request.match_info["name"])

    app.router.add_get("/", index)
    app.router.add_get("/static/{name}", asset)
    return app


async def _fetch(app: web.Application, path: str) -> tuple[int, str]:
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    try:
        port = site._server.sockets[0].getsockname()[1]
        async with aiohttp.ClientSession() as s:
            async with s.get(f"http://127.0.0.1:{port}{path}") as r:
                return r.status, await r.text()
    finally:
        await runner.cleanup()


async def test_get_root_serves_index_html():
    status, body = await _fetch(_make_app(), "/")
    assert status == 200
    assert "app.js" in body
    assert "app.css" in body


async def test_app_js_is_served():
    status, _ = await _fetch(_make_app(), "/static/app.js")
    assert status == 200


async def test_fetches_are_relative_no_absolute_api_paths():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    # все запросы — относительные "api/..." (Telegram WebView + tailscale),
    # без абсолютного "/api" и без хоста
    assert 'fetch("api/' in js
    assert '"/api' not in js
    assert '"/api' not in html


async def test_no_external_assets_except_telegram_webapp_js():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    # единственный внешний ресурс — telegram-web-app.js, никаких CDN/шрифтов
    assert "telegram.org/js/telegram-web-app.js" in html
    assert "fonts.googleapis" not in html
    assert "cdn." not in html