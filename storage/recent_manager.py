"""
storage/recent_manager.py

Persists recently-launched launcher history with id, label, and timestamp.

Storage format  (data/recents.json)
------------------------------------
[
  {
    "id":        "<uuid4>",
    "label":     "GitHub",
    "timestamp": "2024-01-15T14:32:00"
  },
  ...
]

Rules
-----
- Maximum MAX_ITEMS entries kept at all times.
- Adding an id that already exists moves it to the front (no duplicates).
- Ids that no longer exist in the launcher list are silently filtered out
  by get_recent_launchers(), but kept in history so labels remain if needed.
- Writes are atomic  (temp file → os.replace).
- Corrupt files are backed up and replaced with an empty list.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

MAX_ITEMS  = 5
_SCHEMA_VERSION = 1

_HERE      = Path(__file__).parent
_DATA_FILE = _HERE.parent / "data" / "recents.json"

# Required fields that every history entry must have
_REQUIRED = {"id", "label", "timestamp"}


# ─────────────────────────────────────────────────────────────────────────────

class RecentManager:
    """
    Manages recently-launched launcher history.

    Each entry stores id, display label, and an ISO-8601 timestamp so the
    history is meaningful even after launchers are edited or deleted.

    Parameters
    ----------
    filepath : path to the JSON file (defaults to data/recents.json)
    """

    def __init__(self, filepath: str | Path = _DATA_FILE) -> None:
        self._path = Path(filepath).resolve()
        self._path.parent.mkdir(parents=True, exist_ok=True)

    # ── Public write API ──────────────────────────────────────────────────────

    def add(self, launcher_id: str, label: str = "") -> list[dict[str, Any]]:
        """
        Prepend a new history entry for *launcher_id*.

        - Deduplicates by id (existing entry is removed before prepending).
        - Trims to MAX_ITEMS after inserting.
        - Updates the stored label and timestamp if the entry already existed.
        - Persists atomically.

        Returns the updated entry list.
        """
        if not launcher_id:
            return self.load_entries()

        entries = self.load_entries()

        # Remove any existing entry with the same id
        entries = [e for e in entries if e.get("id") != launcher_id]

        # Build the new entry
        entry: dict[str, Any] = {
            "id":        launcher_id,
            "label":     label.strip() or "—",
            "timestamp": _now(),
        }
        entries.insert(0, entry)
        entries = entries[:MAX_ITEMS]

        self._write(entries)
        log.debug(
            "RecentManager: added '%s' (%s), history now %d entries",
            label, launcher_id[:8], len(entries),
        )
        return entries

    def clear(self) -> None:
        """Erase all history."""
        self._write([])
        log.info("RecentManager: history cleared")

    # ── Public read API ───────────────────────────────────────────────────────

    def load_entries(self) -> list[dict[str, Any]]:
        """
        Return the full history as a list of entry dicts, most-recent first.

        Each dict contains:  id, label, timestamp
        Returns [] on missing file, corrupt data, or any IO error.
        """
        if not self._path.exists():
            return []

        raw = self._read_raw()
        if raw is None:
            return []

        # Validate and filter entries
        entries = raw if isinstance(raw, list) else []
        valid   = [e for e in entries if _is_valid_entry(e)]

        if len(valid) < len(entries):
            log.warning(
                "RecentManager: dropped %d malformed entries on load",
                len(entries) - len(valid),
            )

        return valid[:MAX_ITEMS]

    def load(self) -> list[str]:
        """
        Return just the launcher ids from history, most-recent first.
        Backward-compatible convenience wrapper over load_entries().
        """
        return [e["id"] for e in self.load_entries()]

    def get_recent_launchers(
        self,
        all_launchers: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """
        Return launcher dicts ordered by recency.

        Entries whose id exists in *all_launchers* are returned as the full
        live launcher dict (so icon, target, etc. are always current).
        Entries whose id has been deleted from the launcher list are skipped
        — the history entry preserves the label for display, but we don't
        surface partial data to the tray menu.

        Parameters
        ----------
        all_launchers : live launcher list from JsonManager.load_launchers()
        """
        live_index: dict[str, dict[str, Any]] = {
            e["id"]: e for e in all_launchers if "id" in e
        }
        result = []
        for entry in self.load_entries():
            lid = entry.get("id", "")
            if lid in live_index:
                result.append(live_index[lid])
        return result

    def get_history_entries(self) -> list[dict[str, Any]]:
        """
        Return the raw history entries including entries for deleted launchers.
        Useful for display in a history panel (future feature).
        """
        return self.load_entries()

    # ── Internal IO ───────────────────────────────────────────────────────────

    def _read_raw(self) -> list[Any] | None:
        """
        Parse the JSON file.
        On corruption: back up the file and return None.
        """
        try:
            text = self._path.read_text(encoding="utf-8")
            data = json.loads(text)

            # Accept both old format (list of strings) and new format (list of dicts)
            if isinstance(data, list):
                return self._migrate_if_needed(data)

            raise ValueError(f"Root element is not a list: {type(data)}")

        except (json.JSONDecodeError, ValueError, UnicodeDecodeError) as exc:
            log.error("RecentManager: corrupt file %s — %s", self._path, exc)
            self._backup_corrupt()
            return None

        except OSError as exc:
            log.error("RecentManager: cannot read %s — %s", self._path, exc)
            return None

    def _write(self, entries: list[dict[str, Any]]) -> None:
        """
        Atomically write *entries* to disk.
        Uses a temp file + os.replace so a crash mid-write never corrupts data.
        """
        tmp = self._path.with_suffix(".tmp")
        try:
            tmp.write_text(
                json.dumps(entries, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            os.replace(tmp, self._path)         # atomic on POSIX and Windows
        except OSError as exc:
            log.error("RecentManager: write failed — %s", exc)
            tmp.unlink(missing_ok=True)

    def _backup_corrupt(self) -> None:
        """Move the corrupt file to a timestamped backup path."""
        ts  = datetime.now().strftime("%Y%m%d_%H%M%S")
        dst = self._path.parent / f"{self._path.stem}.CORRUPT.{ts}.json"
        try:
            shutil.copy2(self._path, dst)
            self._path.unlink()
            log.info("RecentManager: corrupt file backed up to %s", dst)
        except OSError as exc:
            log.warning("RecentManager: could not back up corrupt file — %s", exc)

    # ── Migration ─────────────────────────────────────────────────────────────

    @staticmethod
    def _migrate_if_needed(data: list[Any]) -> list[dict[str, Any]]:
        """
        Transparently upgrade old flat-id format to the new rich format.

        Old: ["<uuid>", "<uuid>", ...]
        New: [{"id": "<uuid>", "label": "—", "timestamp": "..."}, ...]
        """
        if not data:
            return []

        # Already new format — pass through
        if isinstance(data[0], dict):
            return data

        # Old format (list of id strings) — migrate
        migrated = [
            {"id": str(item), "label": "—", "timestamp": _now()}
            for item in data
            if isinstance(item, str) and item
        ]
        log.info(
            "RecentManager: migrated %d entries from old id-only format",
            len(migrated),
        )
        return migrated


# ── Helpers ───────────────────────────────────────────────────────────────────

def _now() -> str:
    """Current local time as an ISO-8601 string (no microseconds)."""
    return datetime.now().replace(microsecond=0).isoformat()


def _is_valid_entry(entry: Any) -> bool:
    """True iff *entry* is a dict with all required fields non-empty."""
    if not isinstance(entry, dict):
        return False
    return all(
        isinstance(entry.get(f), str) and entry[f].strip()
        for f in _REQUIRED
    )