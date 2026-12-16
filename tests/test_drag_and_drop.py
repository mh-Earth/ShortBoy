import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData
from PySide6.QtWidgets import QApplication

from widgets.grid_widget import GridWidget


class _DropEvent:
    def __init__(self, mime_data: QMimeData) -> None:
        self._mime_data = mime_data
        self.accepted = False
        self.ignored = False

    def mimeData(self) -> QMimeData:
        return self._mime_data

    def acceptProposedAction(self) -> None:
        self.accepted = True

    def ignore(self) -> None:
        self.ignored = True


class DragAndDropTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_cross_category_drop_swaps_launcher_order(self) -> None:
        grid = GridWidget()
        grid.load_buttons([
            {
                "id": "work-app",
                "label": "Work app",
                "target": "work.exe",
                "type": "app",
                "category": "Work",
                "position": 0,
            },
            {
                "id": "personal-app",
                "label": "Personal app",
                "target": "personal.exe",
                "type": "app",
                "category": "Personal",
                "position": 1,
            },
        ])
        order_changes: list[list[str]] = []
        grid.order_changed.connect(order_changes.append)

        mime_data = QMimeData()
        mime_data.setData("application/x-shortboy-launcher", b"work-app")
        drag_enter = _DropEvent(mime_data)
        grid._buttons[1].dragEnterEvent(drag_enter)
        drop = _DropEvent(mime_data)
        grid._buttons[1].dropEvent(drop)

        self.assertTrue(drag_enter.accepted)
        self.assertTrue(drop.accepted)
        self.assertEqual(grid._current_id_order(), ["personal-app", "work-app"])
        self.assertEqual(order_changes, [["personal-app", "work-app"]])
        grid.close()

    def test_external_text_drop_is_ignored(self) -> None:
        grid = GridWidget()
        grid.load_buttons([{
            "id": "launcher",
            "label": "Launcher",
            "target": "launcher.exe",
            "type": "app",
            "category": "Work",
            "position": 0,
        }])
        mime_data = QMimeData()
        mime_data.setText("unrelated text")
        event = _DropEvent(mime_data)

        grid._buttons[0].dragEnterEvent(event)

        self.assertTrue(event.ignored)
        grid.close()

    def test_launcher_label_visibility_survives_grid_rebuilds(self) -> None:
        grid = GridWidget()
        launcher = {
            "id": "launcher",
            "label": "Launcher",
            "target": "launcher.exe",
            "type": "app",
        }

        grid.load_buttons([launcher], show_add_existing=True)
        grid.set_launcher_labels_visible(False)
        self.assertFalse(grid._buttons[0]._show_label)
        self.assertFalse(grid._add_tile._show_label)
        self.assertFalse(grid._existing_tile._show_label)

        grid.load_buttons([launcher], show_add_existing=True)
        self.assertFalse(grid._buttons[0]._show_label)
        self.assertFalse(grid._add_tile._show_label)
        self.assertFalse(grid._existing_tile._show_label)

        grid.set_launcher_labels_visible(True)
        self.assertTrue(grid._buttons[0]._show_label)
        self.assertTrue(grid._add_tile._show_label)
        self.assertTrue(grid._existing_tile._show_label)
        grid.close()


if __name__ == "__main__":
    unittest.main()
