"""Prometheus homelab: лежащие deployment'ы и мало места на дисках."""

from __future__ import annotations

import aiohttp

_ALIVE = "count(kube_deployment_spec_replicas) and on() count(node_filesystem_avail_bytes)"
_DOWN = "kube_deployment_status_replicas_available < kube_deployment_spec_replicas"
_DISK = 'node_filesystem_avail_bytes{mountpoint=~"/|/mnt/hdd"} / node_filesystem_size_bytes < 0.12'


class PrometheusError(Exception):
    """Prometheus не отвечает или не получает метрик."""


class PrometheusClient:
    def __init__(self, session: aiohttp.ClientSession, url: str) -> None:
        self._session = session
        self._url = url.rstrip("/") + "/api/v1/query"

    async def _query(self, expr: str) -> list[tuple[dict, float]]:
        try:
            async with self._session.get(self._url, params={"query": expr},
                                         timeout=aiohttp.ClientTimeout(total=10)) as resp:
                resp.raise_for_status()
                rows = (await resp.json())["data"]["result"]
            return [(r["metric"], float(r["value"][1])) for r in rows]
        except (aiohttp.ClientError, TimeoutError, KeyError, TypeError, ValueError) as exc:
            raise PrometheusError(type(exc).__name__) from exc

    async def problems(self, known: set[str]) -> dict[str, str]:
        """Имя → текст. Диск плох ниже 10 %, а уже известный — пока не поднимется до 12 %."""
        if not await self._query(_ALIVE):  # иначе пустой ответ выглядел бы как «всё в порядке»
            raise PrometheusError("no metrics")
        out = {}
        for m, _ in await self._query(_DOWN):
            name = f"{m['namespace']}/{m['deployment']}"
            out[name] = f"{name}: сервис не работает"
        for m, free in await self._query(_DISK):
            name = f"диск {m['mountpoint']}"
            if free < 0.10 or name in known:
                out[name] = f"{name}: свободно {free:.0%}"
        return out
