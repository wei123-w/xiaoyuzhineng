from __future__ import annotations

import os
from pathlib import Path

APP_DIR = Path(os.environ.get("APPDATA", Path.home())) / "XiaoYuGIS"
DB_PATH = APP_DIR / "xiaoyu.sqlite3"
SCRIPT_DIR = APP_DIR / "scripts"
DEFAULT_TIMEOUT = 90


def ensure_app_dirs() -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    SCRIPT_DIR.mkdir(parents=True, exist_ok=True)
