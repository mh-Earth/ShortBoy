import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from storage.config_manager import ConfigManager
from storage.database_manager import DatabaseError, DatabaseManager


class DatabaseManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.db_path = self.root / "shortboy.db"
        self.launchers_path = self.root / "launchers.json"
        self.config_path = self.root / "config.json"
        self.launchers_path.write_text(json.dumps({
            "version": 1,
            "launchers": [{
                "id": "test-launcher",
                "label": "Example",
                "target": "https://example.com",
                "type": "url",
                "category": "Web",
                "position": 0,
            }],
        }), encoding="utf-8")
        self.config_path.write_text(json.dumps({
            "version": 1,
            "appearance": {"theme": "glass"},
            "general": {"categories": ["Web", "Uncategorized"]},
        }), encoding="utf-8")
        self.database = DatabaseManager(
            self.db_path,
            self.launchers_path,
            self.config_path,
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_imports_legacy_json_once_and_persists_config(self) -> None:
        launchers = self.database.load_launchers()
        self.assertEqual(len(launchers), 1)
        self.assertEqual(launchers[0]["label"], "Example")
        self.assertEqual(launchers[0]["category"], "Web")

        config = ConfigManager(self.database)
        self.assertEqual(config.get("appearance.theme"), "glass")
        config.set("appearance.tile_size", "large")

        self.launchers_path.write_text(
            json.dumps({"version": 1, "launchers": []}),
            encoding="utf-8",
        )
        reopened = DatabaseManager(
            self.db_path,
            self.launchers_path,
            self.config_path,
        )
        self.assertEqual(len(reopened.load_launchers()), 1)
        self.assertEqual(
            ConfigManager(reopened).get("appearance.tile_size"),
            "large",
        )

    def test_launcher_crud_and_ordering(self) -> None:
        database = DatabaseManager(
            self.root / "crud.db",
            legacy_launchers_path=None,
            legacy_config_path=None,
        )
        first = database.add_launcher({
            "label": "First",
            "target": "first.exe",
            "type": "app",
        })
        second = database.add_launcher({
            "label": "Second",
            "target": "https://example.org",
            "type": "url",
        })
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)

        assert first is not None and second is not None
        self.assertTrue(database.update_launcher(
            first["id"], {"label": "Updated"}
        ))
        self.assertTrue(database.reorder([second["id"], first["id"]]))
        self.assertEqual(
            [entry["label"] for entry in database.load_launchers()],
            ["Second", "Updated"],
        )
        self.assertTrue(database.remove_launcher(second["id"]))
        self.assertEqual(
            [entry["label"] for entry in database.load_launchers()],
            ["Updated"],
        )

    def test_partial_reorder_preserves_unselected_launcher_slots(self) -> None:
        database = DatabaseManager(
            self.root / "partial-reorder.db",
            legacy_launchers_path=None,
            legacy_config_path=None,
        )
        first = database.add_launcher({
            "label": "First",
            "target": "first.exe",
            "type": "app",
            "category": "Work",
        })
        hidden = database.add_launcher({
            "label": "Hidden",
            "target": "hidden.exe",
            "type": "app",
            "category": "Personal",
        })
        third = database.add_launcher({
            "label": "Third",
            "target": "third.exe",
            "type": "app",
            "category": "Work",
        })
        assert first is not None and hidden is not None and third is not None

        self.assertTrue(database.reorder([third["id"], first["id"]]))
        self.assertEqual(
            [entry["label"] for entry in database.load_launchers()],
            ["Third", "Hidden", "First"],
        )

    def test_bulk_category_update_is_atomic(self) -> None:
        database = DatabaseManager(
            self.root / "categories.db",
            legacy_launchers_path=None,
            legacy_config_path=None,
        )
        first = database.add_launcher({
            "label": "First",
            "target": "first.exe",
            "type": "app",
        })
        second = database.add_launcher({
            "label": "Second",
            "target": "second.exe",
            "type": "app",
        })
        assert first is not None and second is not None

        self.assertTrue(database.update_launcher_categories(
            [first["id"], second["id"]], "Work"
        ))
        self.assertEqual(
            [entry["category"] for entry in database.load_launchers()],
            ["Work", "Work"],
        )

        self.assertFalse(database.update_launcher_categories(
            [first["id"], "missing-id"], "Personal"
        ))
        self.assertEqual(
            [entry["category"] for entry in database.load_launchers()],
            ["Work", "Work"],
        )

    def test_database_read_failures_are_not_reported_as_empty_data(self) -> None:
        database = DatabaseManager(
            self.root / "broken.db",
            legacy_launchers_path=None,
            legacy_config_path=None,
        )
        broken_path = self.root / "not-a-database"
        broken_path.mkdir()
        database._path = broken_path

        with self.assertLogs("storage.database_manager", level="ERROR"):
            with self.assertRaises(DatabaseError):
                database.load_launchers()
            with self.assertRaises(DatabaseError):
                database.load_settings()

    def test_json_backup_replaces_launchers_and_settings(self) -> None:
        source = DatabaseManager(
            self.root / "backup-source.db",
            legacy_launchers_path=None,
            legacy_config_path=None,
        )
        source.add_launcher({
            "id": "backup-launcher",
            "label": "Backed up",
            "target": "backup.exe",
            "type": "app",
        })
        self.assertTrue(source.save_settings({
            "appearance": {"show_launcher_labels": False},
        }))

        self.database.import_backup(source.export_backup())

        self.assertEqual(
            [entry["label"] for entry in self.database.load_launchers()],
            ["Backed up"],
        )
        self.assertEqual(
            self.database.load_settings()["appearance.show_launcher_labels"],
            False,
        )

    def test_invalid_backup_does_not_replace_existing_data(self) -> None:
        before = self.database.export_backup()
        invalid_backup = {
            "format": "shortboy-json-backup",
            "version": 1,
            "launchers": [
                {
                    "id": "duplicate",
                    "label": "First",
                    "target": "first.exe",
                    "type": "app",
                },
                {
                    "id": "duplicate",
                    "label": "Second",
                    "target": "second.exe",
                    "type": "app",
                },
            ],
            "settings": {},
        }

        with self.assertRaises(ValueError):
            self.database.import_backup(invalid_backup)

        self.assertEqual(self.database.export_backup(), before)

    def test_invalid_backup_settings_do_not_replace_existing_data(self) -> None:
        before = self.database.export_backup()
        invalid_backup = {
            "format": "shortboy-json-backup",
            "version": 1,
            "launchers": [],
            "settings": {"appearance": {"tile_size": []}},
        }

        with self.assertRaises(ValueError):
            self.database.import_backup(invalid_backup)

        self.assertEqual(self.database.export_backup(), before)

    def test_default_database_migrates_legacy_database_and_icons(self) -> None:
        legacy_dir = self.root / "legacy"
        legacy_icons = legacy_dir / "icons"
        legacy_icons.mkdir(parents=True)
        old_icon = legacy_icons / "app.png"
        old_icon.write_bytes(b"legacy icon")
        old_database_path = legacy_dir / "shortboy.db"
        legacy_database = DatabaseManager(
            old_database_path,
            legacy_launchers_path=None,
            legacy_config_path=None,
        )
        legacy_database.add_launcher({
            "id": "legacy-app",
            "label": "Legacy app",
            "target": "legacy.exe",
            "type": "app",
            "icon": str(old_icon),
        })
        user_data = self.root / "user-data"

        with (
            patch("storage.database_manager._LEGACY_DATA_DIR", legacy_dir),
            patch("storage.database_manager._LEGACY_DB_FILE", old_database_path),
            patch("storage.database_manager.user_data_dir", return_value=user_data),
        ):
            migrated = DatabaseManager(
                legacy_launchers_path=None,
                legacy_config_path=None,
            )

        migrated_icon = user_data / "icons" / "app.png"
        self.assertTrue(migrated_icon.is_file())
        self.assertEqual(
            migrated.load_launchers()[0]["icon"],
            str(migrated_icon.resolve()),
        )


if __name__ == "__main__":
    unittest.main()
