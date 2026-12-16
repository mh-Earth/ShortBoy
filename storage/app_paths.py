"""Per-user application data paths."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def user_data_dir() -> Path:
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / "ShortBoy"
        return Path.home() / "AppData" / "Local" / "ShortBoy"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ShortBoy"

    data_home = os.environ.get("XDG_DATA_HOME")
    base = Path(data_home) if data_home else Path.home() / ".local" / "share"
    return base / "shortboy"
