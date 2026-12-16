"""
storage/config_manager.py

Application configuration backed by the shared SQLite database.
Deliberately separate from:
  - DatabaseManager launcher records
  - SettingsManager (QSettings / OS-level preferences like window geometry)

Features
--------
- Dot-notation key access:  get("appearance.tile_size")
- Deep-merge with defaults so new config keys are always present after upgrade
- Dot-notation settings are stored as serialized values in SQLite.
"""
from __future__ import annotations

import copy
import logging
from typing import Any

from storage.database_manager import DatabaseManager

log = logging.getLogger(__name__)

# ── Schema version ────────────────────────────────────────────────────────────
SCHEMA_VERSION = 1

# ── Default configuration ─────────────────────────────────────────────────────
DEFAULTS: dict[str, Any] = {
    "version": SCHEMA_VERSION,
    "appearance": {
        "tile_size": "medium",    # "small" | "medium" | "large"
        "theme"    : "dark",      # folder name inside themes/
        "show_launcher_labels": True,
    },
    "general": {
        "categories": [
            "Work",
            "Development",
            "Communication",
            "Media",
            "Finance",
            "Utilities",
            "Personal",
            "Uncategorized",
        ],
    },
}


# ─────────────────────────────────────────────────────────────────────────────

class ConfigManager:
    """
    Persistent SQLite application config with dot-notation key access.

    Usage
    -----
        cm = ConfigManager(database)
        size = cm.get("appearance.tile_size", default="medium")
        cm.set("appearance.tile_size", "large")   # saves immediately
        section = cm.get_section("appearance")     # {"tile_size": "large"}
    """

    def __init__(self, database: DatabaseManager | None = None) -> None:
        self._database = database or DatabaseManager()
        saved = self._database.load_settings()
        self._data = _deep_merge(DEFAULTS, _unflatten(saved))
        if not saved:
            self._save()

    def reload(self) -> None:
        """Reload settings after a database restore."""
        saved = self._database.load_settings()
        self._data = _deep_merge(DEFAULTS, _unflatten(saved))

    def export_backup(self) -> dict[str, Any]:
        return self._database.export_backup()

    def import_backup(self, backup: Any) -> None:
        self._database.import_backup(backup)
        self.reload()

    # ── Public read API ───────────────────────────────────────────────────────

    def get(self, key: str, default: Any = None) -> Any:
        """
        Return the value at *key* (dot-separated path), or *default*.

        Examples
        --------
        cm.get("appearance.tile_size")          → "medium"
        cm.get("appearance.missing_key", "x")   → "x"
        """
        return _get_nested(self._data, key.split("."), default)

    def get_section(self, section: str) -> dict[str, Any]:
        """Return a shallow copy of a top-level section dict."""
        return dict(self._data.get(section, {}))

    def get_categories(self) -> list[str]:
        """Return unique, non-empty category names, always including Uncategorized."""
        raw = self.get("general.categories", [])
        categories = []
        seen = set()
        if isinstance(raw, list):
            for value in raw:
                if not isinstance(value, str):
                    continue
                name = value.strip()
                key = name.casefold()
                if name and key != "all" and key not in seen:
                    categories.append(name)
                    seen.add(key)
        if "uncategorized" not in seen:
            categories.append("Uncategorized")
        return categories

    def set_categories(self, categories: list[str]) -> None:
        """Persist category names, preserving order and ensuring the fallback exists."""
        cleaned = []
        seen = set()
        for value in categories:
            name = value.strip()
            key = name.casefold()
            if name and key != "all" and key not in seen:
                cleaned.append(name)
                seen.add(key)
        if "uncategorized" not in seen:
            cleaned.append("Uncategorized")
        self.set("general.categories", cleaned)

    def all_keys(self) -> list[str]:
        """Return all dot-notation keys present in the config."""
        return list(_flatten(self._data))

    # ── Public write API ──────────────────────────────────────────────────────

    def set(self, key: str, value: Any) -> None:
        """
        Set *key* (dot-separated path) to *value* and save immediately.

        Creates intermediate dicts if needed.
        """
        _set_nested(self._data, key.split("."), value)
        self._save()
        log.debug("Config: set %s = %r", key, value)

    def update_section(self, section: str, data: dict[str, Any]) -> None:
        """Merge *data* into *section* and save."""
        if section not in self._data or not isinstance(self._data[section], dict):
            self._data[section] = {}
        self._data[section].update(data)
        self._save()

    def reset_to_defaults(self) -> None:
        """Restore all settings to their default values."""
        self._data = copy.deepcopy(DEFAULTS)
        self._save()
        log.info("Config: reset to defaults")

    # ── Persistence ───────────────────────────────────────────────────────────

    def _save(self) -> None:
        """Persist current config values in SQLite."""
        if not self._database.save_settings(self._data):
            log.error("Config: database write failed")


# ── Internal helpers ──────────────────────────────────────────────────────────

def _get_nested(d: dict, keys: list[str], default: Any = None) -> Any:
    for key in keys:
        if not isinstance(d, dict) or key not in d:
            return default
        d = d[key]
    return d


def _set_nested(d: dict, keys: list[str], value: Any) -> None:
    for key in keys[:-1]:
        if key not in d or not isinstance(d[key], dict):
            d[key] = {}
        d = d[key]
    d[keys[-1]] = value


def _deep_merge(base: dict, override: dict) -> dict:
    """
    Recursively merge *override* into a deep copy of *base*.
    Nested dicts are merged; all other types are replaced by the override.
    Keys in *base* not present in *override* are preserved.
    """
    result = copy.deepcopy(base)
    for key, val in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(val, dict):
            result[key] = _deep_merge(result[key], val)
        else:
            result[key] = val
    return result


def _flatten(d: dict, prefix: str = "") -> list[str]:
    """Return all leaf keys as dot-separated paths."""
    keys = []
    for k, v in d.items():
        full = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            keys.extend(_flatten(v, full))
        else:
            keys.append(full)
    return keys


def _unflatten(values: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in values.items():
        _set_nested(result, key.split("."), value)
    return result