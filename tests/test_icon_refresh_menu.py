import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from widgets.grid_widget import GridWidget


class _Action:
    def __init__(self, text: str) -> None:
        self._text = text

    def text(self) -> str:
        return self._text

    def isSeparator(self) -> bool:
        return False

    def setObjectName(self, _name: str) -> None:
        pass


class _Menu:
    last_action_texts: list[str] = []

    def __init__(self, _parent) -> None:
        self.actions: list[_Action] = []
        self.chosen_action: _Action | None = None
        type(self).last_action_texts = []

    def setStyleSheet(self, _style: str) -> None:
        pass

    def addAction(self, text: str) -> _Action:
        action = _Action(text)
        self.actions.append(action)
        type(self).last_action_texts.append(text)
        if "Refresh website icon" in text:
            self.chosen_action = action
        return action

    def addSeparator(self) -> None:
        pass

    def exec(self, _position: QPoint) -> _Action | None:
        return self.chosen_action


class _ContextMenuEvent:
    def globalPos(self) -> QPoint:
        return QPoint(10, 10)


class IconRefreshMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _open_context_menu(self, launcher: dict) -> tuple[list[dict], list[str]]:
        grid = GridWidget()
        grid.load_buttons([launcher])
        requested: list[dict] = []
        grid.icon_refresh_requested.connect(requested.append)

        with patch("widgets.launcher_button.QMenu", _Menu):
            grid._buttons[0].contextMenuEvent(_ContextMenuEvent())

        grid.close()
        return requested, _Menu.last_action_texts

    def test_website_context_menu_emits_icon_refresh_request(self) -> None:
        launcher = {
            "id": "website",
            "label": "Website",
            "target": "https://example.com",
            "type": "url",
            "category": "Web",
            "position": 0,
        }

        requested, action_texts = self._open_context_menu(launcher)

        self.assertIn("↻   Refresh website icon", action_texts)
        self.assertEqual(requested, [launcher])

    def test_desktop_app_context_menu_does_not_offer_web_icon_refresh(self) -> None:
        launcher = {
            "id": "desktop-app",
            "label": "Desktop app",
            "target": "C:\\Apps\\app.exe",
            "type": "app",
            "category": "Work",
            "position": 0,
        }

        requested, action_texts = self._open_context_menu(launcher)

        self.assertNotIn("↻   Refresh website icon", action_texts)
        self.assertEqual(requested, [])


if __name__ == "__main__":
    unittest.main()
