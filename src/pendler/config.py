"""Umgebung → Config: liest Pflicht-Variablen aus env und liefert Config."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

_REQUIRED = ("BOT_TOKEN", "ALLOWED_USER_ID")


@dataclass(frozen=True)
class Config:
    bot_token: str
    allowed_user_id: int
    db_path: Path
    web_port: int = 8080


def load_config(env: Mapping[str, str] = os.environ) -> Config:
    """Baut Config aus env; fehlende Pflicht-Variablen → ValueError mit dem Namen."""
    missing = [name for name in _REQUIRED if not env.get(name)]
    if missing:
        raise ValueError(f"Fehlende Umgebungsvariable(n): {', '.join(missing)}")

    return Config(
        bot_token=env["BOT_TOKEN"],
        allowed_user_id=int(env["ALLOWED_USER_ID"]),
        db_path=Path(env.get("DB_PATH", "/data/pendler.db")),
        web_port=int(env.get("WEB_PORT", "8080")),
    )
