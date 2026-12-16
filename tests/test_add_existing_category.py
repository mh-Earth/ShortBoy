import unittest
from unittest.mock import patch

from ui.main_window import MainWindow


class _Storage:
    def __init__(self) -> None:
        self.update: tuple[list[str], str] | None = None

    def update_launcher_categories(
        self,
        launcher_ids: list[str],
        category: str,
    ) -> bool:
        self.update = launcher_ids, category
        return True


class _WindowHarness:
    def __init__(self) -> None:
        self._storage_available = True
        self._category_filter = "Work"
        self._all_launchers = [
            {"id": "already-here", "label": "Same", "category": "work"},
            {"id": "to-move", "label": "Example", "category": "Personal"},
            {"id": "also-move", "label": "Another", "category": "Personal"},
        ]
        self._storage = _Storage()
        self.status: str | None = None
        self.reloaded = False

    def set_status(self, message: str, **_kwargs) -> None:
        self.status = message

    def _load_from_storage(self) -> bool:
        self.reloaded = True
        return True


class AddExistingCategoryTests(unittest.TestCase):
    def test_selected_launchers_move_to_active_category(self) -> None:
        window = _WindowHarness()

        with patch(
            "ui.main_window.ExistingLauncherDialog"
        ) as picker_class:
            picker_class.Accepted = 1
            picker = picker_class.return_value
            picker.exec.return_value = picker_class.Accepted
            picker.selected_launchers.return_value = window._all_launchers[1:]
            MainWindow._on_add_existing_requested(window)

        self.assertEqual(
            window._storage.update,
            (["to-move", "also-move"], "Work"),
        )
        self.assertTrue(window.reloaded)
        self.assertEqual(window.status, "Moved 2 launchers to Work.")
        self.assertEqual(
            picker_class.call_args.args[0],
            [
                {"id": "to-move", "label": "Example", "category": "Personal"},
                {"id": "also-move", "label": "Another", "category": "Personal"},
            ],
        )
        self.assertEqual(
            picker_class.call_args.kwargs["target_category"],
            "Work",
        )


if __name__ == "__main__":
    unittest.main()
