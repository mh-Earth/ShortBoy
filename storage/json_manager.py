"""
storage/json_manager.py

Persistence layer for launcher button data.

File layout
-----------
  data/
    launchers.json       ← live data
    launchers.json.bak   ← auto-backup written before every save
    launchers.CORRUPT.<timestamp>.json  ← kept when a corrupt file is found

Schema (launchers.json)
-----------------------
{
  "version": 1,
  "launchers": [
    {
      "id":         "<uuid4>",
      "label":      "GitHub",
      "target":     "https://github.com",
      "type":       "url",          // "url" | "app"
      "icon":       "",             // file path or "" for initials fallback
      "position":   0,              // grid slot order (0-based)
      "created_at": "2024-01-01T12:00:00",
      "updated_at": "2024-01-01T12:00:00"
    }
  ]
}
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

# ── Schema constants ──────────────────────────────────────────────────────────
SCHEMA_VERSION  = 1
REQUIRED_FIELDS = {"label", "target", "type"}
VALID_TYPES     = {"url", "app"}

# ── Default file location  (<project_root>/data/launchers.json) ───────────────
_HERE      = Path(__file__).parent
_DATA_DIR  = _HERE.parent / "data"
_DATA_FILE = _DATA_DIR / "launchers.json"


# ─────────────────────────────────────────────────────────────────────────────

class JsonManager:
    """
    Read / write launcher metadata to a JSON file.

    All public methods are safe to call even when the file is missing or
    contains invalid data — errors are logged and sane defaults returned.

    Parameters
    ----------
    filepath : path to the JSON file (defaults to data/launchers.json)
    """

    def __init__(self, filepath: str | Path = _DATA_FILE) -> None:
        self._path = Path(filepath).resolve()
        self._path.parent.mkdir(parents=True, exist_ok=True)

    # ── Core public API ───────────────────────────────────────────────────────

    def load_launchers(self) -> list[dict[str, Any]]:
        """
        Return the ordered list of launcher dicts from disk.

        - Creates a default (empty) file when none exists.
        - On corrupt JSON: backs up the file and returns [].
        - Silently drops entries that fail schema validation.
        """
        if not self._path.exists():
            log.info("No data file found — creating default at %s", self._path)
            self._write_document({"version": SCHEMA_VERSION, "launchers": []})
            return []

        raw = self._read_raw()
        if raw is None:          # corrupt — already backed up by _read_raw
            return []

        launchers = raw.get("launchers", [])
        if not isinstance(launchers, list):
            log.warning("'launchers' key is not a list — returning empty")
            return []

        valid = [e for e in launchers if self._is_valid(e)]
        dropped = len(launchers) - len(valid)
        if dropped:
            log.warning("Dropped %d invalid launcher entries on load", dropped)

        return valid

    def save_launchers(self, launchers: list[dict[str, Any]]) -> bool:
        """
        Persist *launchers* to disk atomically.

        Writes to a temp file first, then replaces the live file — so a
        crash mid-write never corrupts the existing data.  Also keeps a
        .bak copy of the previous version.

        Returns True on success, False on any OS error.
        """
        cleaned = [self._normalise(e) for e in launchers if self._is_valid(e)]
        doc = {"version": SCHEMA_VERSION, "launchers": cleaned}
        return self._write_document(doc)

    def add_launcher(self, data: dict[str, Any]) -> dict[str, Any] | None:
        """
        Append a new launcher entry and save immediately.

        *data* must contain at minimum: ``label``, ``target``, ``type``.

        Returns the completed entry (with generated id, timestamps, position)
        or None if data is invalid / save fails.
        """
        if not self._is_valid(data):
            log.error("add_launcher: invalid data %r", data)
            return None

        launchers = self.load_launchers()
        entry = self._build_entry(data, position=len(launchers))
        launchers.append(entry)

        if not self.save_launchers(launchers):
            return None

        log.info("Added launcher '%s' at position %d", entry["label"], entry["position"])
        return entry

    def remove_launcher(self, launcher_id: str) -> bool:
        """
        Delete the entry with *launcher_id* and re-pack positions.
        Returns True if an entry was found and removed.
        """
        launchers = self.load_launchers()
        before = len(launchers)
        launchers = [e for e in launchers if e.get("id") != launcher_id]

        if len(launchers) == before:
            log.warning("remove_launcher: id '%s' not found", launcher_id)
            return False

        self._repack_positions(launchers)
        self.save_launchers(launchers)
        log.info("Removed launcher id='%s'", launcher_id)
        return True

    def update_launcher(self, launcher_id: str, changes: dict[str, Any]) -> bool:
        """
        Merge *changes* into the entry whose id matches *launcher_id*.
        Returns True if found and updated.
        """
        launchers = self.load_launchers()
        for entry in launchers:
            if entry.get("id") == launcher_id:
                # Guard: don't allow overwriting id or created_at
                changes.pop("id", None)
                changes.pop("created_at", None)
                entry.update(changes)
                entry["updated_at"] = _now()
                self.save_launchers(launchers)
                log.info("Updated launcher id='%s'", launcher_id)
                return True

        log.warning("update_launcher: id '%s' not found", launcher_id)
        return False

    def get_launcher(self, launcher_id: str) -> dict[str, Any] | None:
        """Return the entry with *launcher_id*, or None."""
        for entry in self.load_launchers():
            if entry.get("id") == launcher_id:
                return entry
        return None

    def reorder(self, ordered_ids: list[str]) -> bool:
        """
        Re-assign *position* values to match *ordered_ids*.
        IDs absent from the list are appended at the end in their current order.
        """
        launchers = self.load_launchers()
        index = {e["id"]: e for e in launchers}

        reordered: list[dict] = []
        seen: set[str] = set()

        for launcher_id in ordered_ids:
            if launcher_id in index:
                reordered.append(index[launcher_id])
                seen.add(launcher_id)

        for entry in launchers:
            if entry["id"] not in seen:
                reordered.append(entry)

        self._repack_positions(reordered)
        return self.save_launchers(reordered)

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _read_raw(self) -> dict[str, Any] | None:
        """
        Parse the JSON file.  On failure, back up the corrupt file and
        return None.
        """
        try:
            text = self._path.read_text(encoding="utf-8")
            data = json.loads(text)
            if not isinstance(data, dict):
                raise ValueError("Root is not a JSON object")
            return data

        except (json.JSONDecodeError, ValueError, UnicodeDecodeError) as exc:
            log.error("Corrupt JSON at %s: %s", self._path, exc)
            self._backup_corrupt()
            return None

        except OSError as exc:
            log.error("Cannot read %s: %s", self._path, exc)
            return None

    def _write_document(self, doc: dict[str, Any]) -> bool:
        """
        Atomically write *doc* as JSON.
        Keeps a .bak of the current file before replacing it.
        """
        tmp = self._path.with_suffix(".tmp")
        try:
            # Write to temp
            tmp.write_text(
                json.dumps(doc, indent=2, ensure_ascii=False),
                encoding="utf-8"
            )
            # Rotate backup
            if self._path.exists():
                shutil.copy2(self._path, self._path.with_suffix(".json.bak"))
            # Atomic replace
            os.replace(tmp, self._path)
            return True

        except OSError as exc:
            log.error("Failed to write %s: %s", self._path, exc)
            tmp.unlink(missing_ok=True)
            return False

    def _backup_corrupt(self) -> None:
        ts  = datetime.now().strftime("%Y%m%d_%H%M%S")
        dst = self._path.parent / f"launchers.CORRUPT.{ts}.json"
        try:
            shutil.copy2(self._path, dst)
            log.info("Backed up corrupt file to %s", dst)
            self._path.unlink()
        except OSError:
            pass

    # ── Entry helpers ─────────────────────────────────────────────────────────

    @staticmethod
    def _is_valid(entry: Any) -> bool:
        """True iff *entry* is a dict with all required fields non-empty."""
        if not isinstance(entry, dict):
            return False
        for field in REQUIRED_FIELDS:
            if not str(entry.get(field, "")).strip():
                return False
        if entry.get("type") not in VALID_TYPES:
            return False
        return True

    @staticmethod
    def _build_entry(
        data: dict[str, Any], position: int = 0
    ) -> dict[str, Any]:
        """Return a complete, normalised launcher entry from raw *data*."""
        now = _now()
        return {
            "id":         data.get("id") or str(uuid.uuid4()),
            "label":      data["label"].strip(),
            "target":     data["target"].strip(),
            "type":       data["type"],
            "icon":       data.get("icon", "").strip(),
            "position":   data.get("position", position),
            "created_at": data.get("created_at", now),
            "updated_at": data.get("updated_at", now),
        }

    @staticmethod
    def _normalise(entry: dict[str, Any]) -> dict[str, Any]:
        """Ensure every field exists and strip whitespace from strings."""
        now = _now()
        return {
            "id":         entry.get("id") or str(uuid.uuid4()),
            "label":      str(entry.get("label", "")).strip(),
            "target":     str(entry.get("target", "")).strip(),
            "type":       entry.get("type", "url"),
            "icon":       str(entry.get("icon", "")).strip(),
            "position":   int(entry.get("position", 0)),
            "created_at": entry.get("created_at", now),
            "updated_at": entry.get("updated_at", now),
        }

    @staticmethod
    def _repack_positions(launchers: list[dict[str, Any]]) -> None:
        """Re-assign position = 0, 1, 2 … in-place."""
        for i, entry in enumerate(launchers):
            entry["position"] = i


# ── Tiny utility ──────────────────────────────────────────────────────────────

def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat()