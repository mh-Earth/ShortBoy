"""
storage/config_manager.py

Application configuration backed by data/config.json.
Deliberately separate from:
  - JsonManager (launcher button data)
  - SettingsManager (QSettings / OS-level preferences like window geometry)

Features
--------
- Dot-notation key access:  get("appearance.tile_size")
- Deep-merge with defaults so new config keys are always present after upgrade
- Atomic writes (temp file → os.replace)
- Corrupt-file backup + clean recovery
- Schema versioning for future migrations

Schema (data/config.json)
-------------------------
{
  "version": 1,
  "appearance": {
    "tile_size": "medium"
  },
  "general": {}
}
"""
from __future__ import annotations

import copy
import json
import logging
import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

# ── File location ─────────────────────────────────────────────────────────────
_HERE      = Path(__file__).parent
_DATA_FILE = _HERE.parent / "data" / "config.json"

# ── Schema version ────────────────────────────────────────────────────────────
SCHEMA_VERSION = 1

# ── Default configuration ─────────────────────────────────────────────────────
DEFAULTS: dict[str, Any] = {
    "version": SCHEMA_VERSION,
    "appearance": {
        "tile_size": "medium",    # "small" | "medium" | "large"
        "theme"    : "dark",      # folder name inside themes/
    },
    "general": {},
}


# ─────────────────────────────────────────────────────────────────────────────

class ConfigManager:
    """
    Persistent JSON application config with dot-notation key access.

    Parameters
    ----------
    filepath : path to the JSON config file (defaults to data/config.json)

    Usage
    -----
        cm = ConfigManager()
        size = cm.get("appearance.tile_size", default="medium")
        cm.set("appearance.tile_size", "large")   # saves immediately
        section = cm.get_section("appearance")     # {"tile_size": "large"}
    """

    def __init__(self, filepath: str | Path = _DATA_FILE) -> None:
        self._path = Path(filepath).resolve()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        file_existed = self._path.exists()
        self._data   = self._load()
        if not file_existed:
            self._save()   # materialise defaults to disk on first run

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

    # ── IO ────────────────────────────────────────────────────────────────────

    def _load(self) -> dict[str, Any]:
        """
        Read the config file.

        - Missing file: return defaults.
        - Corrupt file: back up, return defaults.
        - Valid file: deep-merge with DEFAULTS so new keys are always present.
        """
        if not self._path.exists():
            log.info("Config: no file at %s — using defaults", self._path)
            return copy.deepcopy(DEFAULTS)

        try:
            raw  = self._path.read_text(encoding="utf-8")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("Config root must be a JSON object")
            merged = _deep_merge(DEFAULTS, data)
            log.debug("Config: loaded from %s", self._path)
            return merged

        except (json.JSONDecodeError, ValueError, UnicodeDecodeError) as exc:
            log.error("Config: corrupt file %s — %s", self._path, exc)
            self._backup_corrupt()
            return copy.deepcopy(DEFAULTS)

        except OSError as exc:
            log.error("Config: cannot read %s — %s", self._path, exc)
            return copy.deepcopy(DEFAULTS)

    def _save(self) -> None:
        """Atomically write current config to disk."""
        tmp = self._path.with_suffix(".tmp")
        try:
            tmp.write_text(
                json.dumps(self._data, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            os.replace(tmp, self._path)
        except OSError as exc:
            log.error("Config: write failed — %s", exc)
            tmp.unlink(missing_ok=True)

    def _backup_corrupt(self) -> None:
        ts  = datetime.now().strftime("%Y%m%d_%H%M%S")
        dst = self._path.parent / f"{self._path.stem}.CORRUPT.{ts}.json"
        try:
            shutil.copy2(self._path, dst)
            self._path.unlink()
            log.info("Config: corrupt file backed up to %s", dst)
        except OSError:
            pass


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