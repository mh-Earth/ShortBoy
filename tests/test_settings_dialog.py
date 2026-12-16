import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QLabel, QMessageBox,
    QPushButton,
)

from dialogs.settings_dialog import SettingsDialog
from storage.config_manager import ConfigManager
from storage.database_manager import DatabaseManager


class SettingsDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.database = DatabaseManager(
            self.root / "shortboy.db",
            legacy_launchers_path=None,
            legacy_config_path=None,
        )
        self.config = ConfigManager(self.database)
        self.dialog = SettingsDialog(self.config)

    def tearDown(self) -> None:
        self.dialog.close()
        self.dialog.deleteLater()
        self.app.processEvents()
        self.temp_dir.cleanup()

    def test_launcher_label_checkbox_persists_setting(self) -> None:
        checkbox = self.dialog.findChild(QCheckBox, "showLauncherLabels")
        self.assertIsNotNone(checkbox)
        assert checkbox is not None

        checkbox.setChecked(False)

        self.assertFalse(
            self.config.get("appearance.show_launcher_labels")
        )

    def test_appearance_checkbox_is_not_clipped(self) -> None:
        self.dialog.show()
        self.app.processEvents()

        checkbox = self.dialog.findChild(QCheckBox, "showLauncherLabels")
        self.assertIsNotNone(checkbox)
        assert checkbox is not None
        panel = self.dialog._stack.widget(0)
        self.assertGreaterEqual(checkbox.height(), 24)
        self.assertGreaterEqual(checkbox.geometry().top(), 0)
        self.assertLess(checkbox.geometry().bottom(), panel.height())
        descriptions = [
            label for label in panel.findChildren(QLabel)
            if label.objectName() == "settingDesc"
        ]
        self.assertTrue(descriptions)
        for description in descriptions:
            self.assertGreaterEqual(
                description.height(),
                description.sizeHint().height(),
            )

    def test_checkbox_uses_dark_contrast_on_light_theme(self) -> None:
        theme_manager = self.dialog._theme_manager
        theme_manager.load_theme("light", self.app)

        stylesheet = self.dialog.styleSheet()
        self.assertIn("color: #182033;", stylesheet)
        self.assertIn("border: 1px solid #182033;", stylesheet)
        self.assertIn("#showLauncherLabels::indicator", stylesheet)

        theme_manager.load_theme("dark", self.app)

    def test_backup_controls_fit_and_import_replaces_data(self) -> None:
        self.dialog._select_panel(1)
        self.dialog.show()
        self.app.processEvents()

        export_button = next(
            button for button in self.dialog.findChildren(QPushButton)
            if button.text().startswith("Export Data")
        )
        import_button = next(
            button for button in self.dialog.findChildren(QPushButton)
            if button.text().startswith("Import Data")
        )
        panel = self.dialog._stack.widget(1)
        self.assertTrue(export_button.isVisible())
        self.assertTrue(import_button.isVisible())
        self.assertLess(export_button.geometry().bottom(), panel.height())
        self.assertLess(import_button.geometry().bottom(), panel.height())

        self.database.add_launcher({
            "id": "original",
            "label": "Original",
            "target": "original.exe",
            "type": "app",
        })
        backup_path = self.root / "backup.json"
        with (
            patch.object(
                QFileDialog,
                "getSaveFileName",
                return_value=(str(backup_path), "JSON backup (*.json)"),
            ),
            patch.object(QMessageBox, "information"),
        ):
            export_button.click()

        backup = json.loads(backup_path.read_text(encoding="utf-8"))
        self.assertEqual(backup["launchers"][0]["id"], "original")

        theme_combo = self.dialog.findChild(QComboBox, "themeCombo")
        self.assertIsNotNone(theme_combo)
        assert theme_combo is not None
        different_theme_index = (
            1 if theme_combo.currentIndex() == 0 else 0
        )
        theme_combo.setCurrentIndex(different_theme_index)
        labels_checkbox = self.dialog.findChild(
            QCheckBox, "showLauncherLabels"
        )
        self.assertIsNotNone(labels_checkbox)
        assert labels_checkbox is not None
        labels_checkbox.setChecked(False)

        self.database.add_launcher({
            "id": "new",
            "label": "New",
            "target": "new.exe",
            "type": "app",
        })
        self.config.set("appearance.theme", "glass")

        with (
            patch.object(
                QFileDialog,
                "getOpenFileName",
                return_value=(str(backup_path), "JSON backup (*.json)"),
            ),
            patch.object(
                QMessageBox,
                "question",
                return_value=QMessageBox.StandardButton.Yes,
            ),
            patch.object(QMessageBox, "information"),
        ):
            import_button.click()

        self.assertEqual(
            [launcher["id"] for launcher in self.database.load_launchers()],
            ["original"],
        )
        self.assertEqual(self.config.get("appearance.theme"), "dark")
        self.assertEqual(
            theme_combo.currentData(),
            self.config.get("appearance.theme"),
        )
        self.assertTrue(labels_checkbox.isChecked())


if __name__ == "__main__":
    unittest.main()
