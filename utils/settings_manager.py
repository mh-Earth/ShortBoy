"""
utils/settings_manager.py
Thin wrapper around QSettings for persistent user preferences.

All keys live under one QSettings scope so they can be read / written
from anywhere in the app without duplicating the org/app name strings.

Usage
-----
    sm = SettingsManager()
    if not sm.get_bool("ui/tray_hint_shown"):
        sm.set("ui/tray_hint_shown", True)
        ...
"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSettings


# Matches the values set in main.py → QApplication.setOrganizationName / setApplicationName
_ORG = "ShortBoyApp"
_APP = "ShortBoy"


class SettingsManager:
    """
    Persistent key/value store backed by QSettings (platform-native:
    registry on Windows, plist on macOS, INI on Linux).
    """

    def __init__(self) -> None:
        self._qs = QSettings(_ORG, _APP)

    # ── Read ──────────────────────────────────────────────────────────────────

    def get(self, key: str, default: Any = None) -> Any:
        """Return the stored value for *key*, or *default* if absent."""
        return self._qs.value(key, default)

    def get_bool(self, key: str, default: bool = False) -> bool:
        """Return a boolean value, safely handling Qt's string coercion."""
        raw = self._qs.value(key, default)
        if isinstance(raw, bool):
            return raw
        # QSettings may return "true"/"false" strings on some platforms
        return str(raw).lower() in ("true", "1", "yes")

    def get_int(self, key: str, default: int = 0) -> int:
        """Return an integer value."""
        try:
            return int(self._qs.value(key, default))
        except (TypeError, ValueError):
            return default

    # ── Write ─────────────────────────────────────────────────────────────────

    def set(self, key: str, value: Any) -> None:
        """Persist *value* under *key*."""
        self._qs.setValue(key, value)
        self._qs.sync()                     # flush to disk immediately

    def remove(self, key: str) -> None:
        """Delete a stored key."""
        self._qs.remove(key)
        self._qs.sync()

    # ── Introspection ─────────────────────────────────────────────────────────

    def all_keys(self) -> list[str]:
        return self._qs.allKeys()

    def __repr__(self) -> str:
        return f"<SettingsManager org={_ORG!r} app={_APP!r} keys={self.all_keys()}>"