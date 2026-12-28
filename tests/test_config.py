from pathlib import Path

import pytest

from pendler.config import load_config


def test_load_config_ok():
    c = load_config({"BOT_TOKEN": "t", "ALLOWED_USER_ID": "42", "DB_PATH": "x.db"})
    assert c.allowed_user_id == 42 and c.db_path == Path("x.db") and c.web_port == 8080


def test_load_config_missing():
    with pytest.raises(ValueError, match="BOT_TOKEN"):
        load_config({"ALLOWED_USER_ID": "1"})
