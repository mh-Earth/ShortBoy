"""SQLite persistence for launchers and application settings."""
from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

log = logging.getLogger(__name__)


class DatabaseError(sqlite3.DatabaseError):
    """Raised when persisted launcher or setting data cannot be read."""


_DATA_DIR = Path(__file__).parent.parent / "data"
_DB_FILE = _DATA_DIR / "shortboy.db"
_LEGACY_LAUNCHERS = _DATA_DIR / "launchers.json"
_LEGACY_CONFIG = _DATA_DIR / "config.json"
_REQUIRED_FIELDS = {"label", "target", "type"}
_VALID_TYPES = {"url", "app"}


class DatabaseManager:
    """Persist launcher records and dot-notation settings in SQLite."""

    def __init__(
        self,
        db_path: str | Path = _DB_FILE,
        legacy_launchers_path: str | Path | None = _LEGACY_LAUNCHERS,
        legacy_config_path: str | Path | None = _LEGACY_CONFIG,
    ) -> None:
        self._path = Path(db_path).resolve()
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise DatabaseError(
                f"Could not create database directory {self._path.parent}: {exc}"
            ) from exc
        self._initialize()
        self._migrate_legacy_json(legacy_launchers_path, legacy_config_path)

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        try:
            conn = sqlite3.connect(self._path, timeout=5)
        except sqlite3.Error as exc:
            raise DatabaseError(
                f"Could not open database at {self._path}: {exc}"
            ) from exc
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            yield conn
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            raise DatabaseError(
                f"Database operation failed at {self._path}: {exc}"
            ) from exc
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _initialize(self) -> None:
        with self._connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS launchers (
                    id TEXT PRIMARY KEY,
                    label TEXT NOT NULL,
                    target TEXT NOT NULL,
                    type TEXT NOT NULL CHECK (type IN ('url', 'app')),
                    icon TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT 'Uncategorized',
                    position INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS launchers_position_idx
                ON launchers(position)
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS migrations (
                    name TEXT PRIMARY KEY,
                    completed_at TEXT NOT NULL
                )
            """)

    def _migrate_legacy_json(
        self,
        launchers_path: str | Path | None,
        config_path: str | Path | None,
    ) -> None:
        if launchers_path is not None:
            self._migrate_legacy_file(
                "launchers_json_v1", Path(launchers_path), self._import_launchers
            )
        if config_path is not None:
            self._migrate_legacy_file(
                "config_json_v1", Path(config_path), self._import_settings
            )

    def _migrate_legacy_file(self, name: str, path: Path, importer) -> None:
        try:
            raw = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            log.error("Could not migrate legacy data from %s: %s", path, exc)
            return

        try:
            with self._connection() as conn:
                exists = conn.execute(
                    "SELECT 1 FROM migrations WHERE name = ?", (name,)
                ).fetchone()
                if exists:
                    return
                if raw is not None:
                    importer(conn, raw)
                conn.execute(
                    "INSERT INTO migrations(name, completed_at) VALUES (?, ?)",
                    (name, _now()),
                )
        except (sqlite3.Error, TypeError, ValueError) as exc:
            log.error("Legacy data migration '%s' failed: %s", name, exc)

    @staticmethod
    def _import_launchers(conn: sqlite3.Connection, raw: Any) -> None:
        if not isinstance(raw, dict) or not isinstance(raw.get("launchers"), list):
            raise ValueError("Legacy launcher file has an invalid structure")
        if conn.execute("SELECT 1 FROM launchers LIMIT 1").fetchone():
            return

        rows = []
        seen_ids: set[str] = set()
        for index, item in enumerate(raw["launchers"]):
            if not _is_valid(item):
                log.warning("Skipping invalid legacy launcher at index %d", index)
                continue
            entry = _normalise_launcher(item, index)
            if entry["id"] in seen_ids:
                entry["id"] = str(uuid.uuid4())
            seen_ids.add(entry["id"])
            rows.append(_launcher_values(entry))

        conn.executemany("""
            INSERT INTO launchers
                (id, label, target, type, icon, category, position, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, rows)
        log.info("Migrated %d launcher records from JSON", len(rows))

    @staticmethod
    def _import_settings(conn: sqlite3.Connection, raw: Any) -> None:
        if not isinstance(raw, dict):
            raise ValueError("Legacy config file has an invalid structure")
        if conn.execute("SELECT 1 FROM app_settings LIMIT 1").fetchone():
            return

        items = [
            (key, json.dumps(value, ensure_ascii=False))
            for key, value in _flatten_settings(raw).items()
        ]
        conn.executemany(
            "INSERT INTO app_settings(key, value) VALUES (?, ?)", items
        )
        log.info("Migrated %d settings from JSON", len(items))

    def load_launchers(self) -> list[dict[str, Any]]:
        try:
            with self._connection() as conn:
                rows = conn.execute(
                    "SELECT * FROM launchers ORDER BY position, id"
                ).fetchall()
            return [dict(row) for row in rows]
        except DatabaseError:
            log.exception("Could not load launcher records from %s", self._path)
            raise

    def save_launchers(self, launchers: list[dict[str, Any]]) -> bool:
        cleaned: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for index, item in enumerate(launchers):
            if not _is_valid(item):
                continue
            entry = _normalise_launcher(item, index)
            if entry["id"] in seen_ids:
                entry["id"] = str(uuid.uuid4())
            seen_ids.add(entry["id"])
            cleaned.append(entry)

        try:
            with self._connection() as conn:
                conn.execute("DELETE FROM launchers")
                conn.executemany("""
                    INSERT INTO launchers
                        (id, label, target, type, icon, category, position, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [_launcher_values(entry) for entry in cleaned])
            return True
        except sqlite3.Error:
            log.exception("Could not save launcher records to %s", self._path)
            return False

    def add_launcher(self, data: dict[str, Any]) -> dict[str, Any] | None:
        if not _is_valid(data):
            log.error("add_launcher: invalid launcher data")
            return None

        entry = _normalise_launcher(data)
        try:
            with self._connection() as conn:
                position = conn.execute(
                    "SELECT COALESCE(MAX(position) + 1, 0) FROM launchers"
                ).fetchone()[0]
                entry["position"] = position
                conn.execute("""
                    INSERT INTO launchers
                        (id, label, target, type, icon, category, position, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, _launcher_values(entry))
            log.info("Added launcher '%s' at position %d", entry["label"], position)
            return entry
        except sqlite3.Error:
            log.exception("Could not add launcher '%s'", entry["label"])
            return None

    def remove_launcher(self, launcher_id: str) -> bool:
        try:
            with self._connection() as conn:
                cursor = conn.execute(
                    "DELETE FROM launchers WHERE id = ?", (launcher_id,)
                )
                if not cursor.rowcount:
                    log.warning("remove_launcher: id '%s' not found", launcher_id)
                    return False
                rows = conn.execute(
                    "SELECT id FROM launchers ORDER BY position, id"
                ).fetchall()
                conn.executemany(
                    "UPDATE launchers SET position = ? WHERE id = ?",
                    [(index, row["id"]) for index, row in enumerate(rows)],
                )
            log.info("Removed launcher id='%s'", launcher_id)
            return True
        except sqlite3.Error:
            log.exception("Could not remove launcher id='%s'", launcher_id)
            return False

    def update_launcher(self, launcher_id: str, changes: dict[str, Any]) -> bool:
        try:
            with self._connection() as conn:
                row = conn.execute(
                    "SELECT * FROM launchers WHERE id = ?", (launcher_id,)
                ).fetchone()
                if row is None:
                    log.warning("update_launcher: id '%s' not found", launcher_id)
                    return False
                entry = dict(row)
                entry.update({
                    key: value
                    for key, value in changes.items()
                    if key in {"label", "target", "type", "icon", "category", "position"}
                })
                if not _is_valid(entry):
                    log.error("update_launcher: invalid changes for id '%s'", launcher_id)
                    return False
                entry["updated_at"] = _now()
                entry = _normalise_launcher(entry)
                conn.execute("""
                    UPDATE launchers
                    SET label = ?, target = ?, type = ?, icon = ?, category = ?,
                        position = ?, updated_at = ?
                    WHERE id = ?
                """, (
                    entry["label"], entry["target"], entry["type"], entry["icon"],
                    entry["category"], entry["position"], entry["updated_at"], launcher_id,
                ))
            log.info("Updated launcher id='%s'", launcher_id)
            return True
        except sqlite3.Error:
            log.exception("Could not update launcher id='%s'", launcher_id)
            return False

    def update_launcher_categories(
        self,
        launcher_ids: list[str],
        category: str,
    ) -> bool:
        ids = list(dict.fromkeys(launcher_ids))
        if not ids:
            return False

        normalized_category = _normalise_category(category)
        placeholders = ", ".join("?" for _ in ids)
        try:
            with self._connection() as conn:
                rows = conn.execute(
                    f"SELECT id FROM launchers WHERE id IN ({placeholders})",
                    ids,
                ).fetchall()
                if len(rows) != len(ids):
                    log.warning(
                        "update_launcher_categories: one or more ids not found"
                    )
                    return False
                updated_at = _now()
                conn.executemany(
                    "UPDATE launchers SET category = ?, updated_at = ? WHERE id = ?",
                    [
                        (normalized_category, updated_at, launcher_id)
                        for launcher_id in ids
                    ],
                )
            log.info(
                "Moved %d launchers to category '%s'",
                len(ids),
                normalized_category,
            )
            return True
        except sqlite3.Error:
            log.exception("Could not update launcher categories")
            return False

    def get_launcher(self, launcher_id: str) -> dict[str, Any] | None:
        try:
            with self._connection() as conn:
                row = conn.execute(
                    "SELECT * FROM launchers WHERE id = ?", (launcher_id,)
                ).fetchone()
            return dict(row) if row else None
        except DatabaseError:
            log.exception("Could not load launcher id='%s'", launcher_id)
            raise

    def reorder(self, ordered_ids: list[str]) -> bool:
        launchers = self.load_launchers()
        by_id = {entry["id"]: entry for entry in launchers}
        reordered_ids = list(dict.fromkeys(
            item_id for item_id in ordered_ids if item_id in by_id
        ))
        reordered = iter(by_id[item_id] for item_id in reordered_ids)
        reordered_set = set(reordered_ids)
        ordered = [
            next(reordered) if entry["id"] in reordered_set else entry
            for entry in launchers
        ]
        for position, entry in enumerate(ordered):
            entry["position"] = position
        return self.save_launchers(ordered)

    def apply_category_changes(self, changes: list[tuple[str, str]]) -> bool:
        if not changes:
            return True
        launchers = self.load_launchers()
        changed = False
        for entry in launchers:
            for old_name, new_name in changes:
                if str(entry.get("category", "")).casefold() == old_name.casefold():
                    entry["category"] = new_name
                    entry["updated_at"] = _now()
                    changed = True
                    break
        return self.save_launchers(launchers) if changed else True

    def load_settings(self) -> dict[str, Any]:
        try:
            with self._connection() as conn:
                rows = conn.execute(
                    "SELECT key, value FROM app_settings"
                ).fetchall()
            settings: dict[str, Any] = {}
            for row in rows:
                try:
                    settings[row["key"]] = json.loads(row["value"])
                except json.JSONDecodeError as exc:
                    raise DatabaseError(
                        f"Invalid setting value stored for key '{row['key']}'"
                    ) from exc
            return settings
        except DatabaseError:
            log.exception("Could not load application settings from %s", self._path)
            raise

    def save_settings(self, settings: dict[str, Any]) -> bool:
        items = [
            (key, json.dumps(value, ensure_ascii=False))
            for key, value in _flatten_settings(settings).items()
        ]
        try:
            with self._connection() as conn:
                conn.execute("DELETE FROM app_settings")
                conn.executemany(
                    "INSERT INTO app_settings(key, value) VALUES (?, ?)", items
                )
            return True
        except (sqlite3.Error, TypeError, ValueError):
            log.exception("Could not save application settings to %s", self._path)
            return False


def _is_valid(entry: Any) -> bool:
    return (
        isinstance(entry, dict)
        and all(str(entry.get(field, "")).strip() for field in _REQUIRED_FIELDS)
        and entry.get("type") in _VALID_TYPES
    )


def _normalise_launcher(
    entry: dict[str, Any], fallback_position: int = 0
) -> dict[str, Any]:
    try:
        position = int(entry.get("position", fallback_position))
    except (TypeError, ValueError):
        position = fallback_position
    now = _now()
    return {
        "id": str(entry.get("id") or uuid.uuid4()),
        "label": str(entry.get("label", "")).strip(),
        "target": str(entry.get("target", "")).strip(),
        "type": entry.get("type", "url"),
        "icon": str(entry.get("icon") or "").strip(),
        "category": _normalise_category(entry.get("category")),
        "position": position,
        "created_at": str(entry.get("created_at") or now),
        "updated_at": str(entry.get("updated_at") or now),
    }


def _launcher_values(entry: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(
        entry[key]
        for key in (
            "id", "label", "target", "type", "icon", "category",
            "position", "created_at", "updated_at",
        )
    )


def _flatten_settings(data: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in data.items():
        name = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict) and value:
            result.update(_flatten_settings(value, name))
        else:
            result[name] = value
    return result


def _normalise_category(value: Any) -> str:
    category = str(value or "").strip()
    return "Uncategorized" if not category or category.casefold() == "all" else category


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat()
