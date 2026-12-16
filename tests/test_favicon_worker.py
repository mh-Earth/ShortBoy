import threading
import unittest
from unittest.mock import patch

from PySide6.QtCore import (
    QCoreApplication,
    QEventLoop,
    QObject,
    QThreadPool,
    QTimer,
    Signal,
    Slot,
)

from ui.main_window import MainWindow, _FaviconFetch


class _ResultReceiver(QObject):
    received = Signal(str, str, str)

    def __init__(self, loop: QEventLoop) -> None:
        super().__init__()
        self.loop = loop
        self.result: tuple[str, str, str] | None = None

    @Slot(str, str, str)
    def on_completed(self, launcher_id: str, icon_path: str, error: str) -> None:
        self.result = (launcher_id, icon_path, error)
        self.loop.quit()


class _RefreshDialog:
    def __init__(self, loop: QEventLoop) -> None:
        self.loop = loop
        self.refreshing: list[bool] = []
        self.result: tuple[str, str] | None = None

    def set_icon_refreshing(self, refreshing: bool) -> None:
        self.refreshing.append(refreshing)

    def isVisible(self) -> bool:
        return True

    def apply_refreshed_icon(self, target: str, icon_path: str) -> bool:
        self.result = target, icon_path
        self.set_icon_refreshing(False)
        self.loop.quit()
        return True


class _RefreshHost(QObject):
    _on_edit_icon_refresh_fetched = MainWindow._on_edit_icon_refresh_fetched

    def __init__(self) -> None:
        super().__init__()
        self._storage_available = True
        self._edit_icon_refreshes: dict[str, tuple[_FaviconFetch, _RefreshDialog]] = {}
        self.status: str | None = None

    def set_status(self, message: str, **_kwargs) -> None:
        self.status = message


class _AutoFetchHost:
    _on_favicon_fetched = MainWindow._on_favicon_fetched

    def __init__(self, task: _FaviconFetch) -> None:
        self._storage_available = True
        self._favicon_tasks = {"launcher-id": task}
        self.canvas = object()
        self._all_launchers = [{
            "id": "launcher-id",
            "label": task.label,
            "target": task.target,
            "icon": "",
        }]
        self.status: str | None = None
        self.status_options: dict[str, object] = {}

    def set_status(self, message: str, **kwargs) -> None:
        self.status = message
        self.status_options = kwargs

    def centralWidget(self) -> object:
        return self.canvas


class _IconRefreshStorage:
    def __init__(self) -> None:
        self.update: tuple[str, dict[str, str]] | None = None

    def update_launcher(self, launcher_id: str, changes: dict[str, str]) -> bool:
        self.update = launcher_id, changes
        return True


class _LauncherRefreshHost(QObject):
    _on_launcher_icon_refresh_requested = (
        MainWindow._on_launcher_icon_refresh_requested
    )
    _on_launcher_icon_refresh_fetched = (
        MainWindow._on_launcher_icon_refresh_fetched
    )

    def __init__(self, loop: QEventLoop) -> None:
        super().__init__()
        self.loop = loop
        self._storage_available = True
        self._launcher_icon_refreshes: dict[str, _FaviconFetch] = {}
        self._all_launchers = [{
            "id": "launcher-id",
            "label": "Example",
            "target": "https://example.com",
            "type": "url",
            "icon": "old-icon.png",
        }]
        self._storage = _IconRefreshStorage()
        self.canvas = object()
        self.status: str | None = None
        self.reloaded = False

    def set_status(self, message: str, **_kwargs) -> None:
        self.status = message

    def centralWidget(self) -> object:
        return self.canvas

    def _load_from_storage(self) -> bool:
        self.reloaded = True
        self.loop.quit()
        return True


class FaviconWorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def test_fetch_runs_in_background_and_emits_result(self) -> None:
        main_thread = threading.get_ident()
        fetch_thread: list[int] = []
        loop = QEventLoop()
        receiver = _ResultReceiver(loop)
        task = _FaviconFetch("launcher-id", "Example", "https://example.com")
        task.setAutoDelete(False)
        task.signals.completed.connect(receiver.on_completed)

        def fake_download(_target: str) -> str:
            fetch_thread.append(threading.get_ident())
            return "cached-icon.png"

        with patch("ui.main_window.download_favicon", side_effect=fake_download):
            pool = QThreadPool()
            pool.start(task)
            QTimer.singleShot(3_000, loop.quit)
            loop.exec()
            self.assertTrue(pool.waitForDone(1_000))

        self.assertNotEqual(fetch_thread[0], main_thread)
        self.assertEqual(
            receiver.result,
            ("launcher-id", "cached-icon.png", ""),
        )

    def test_edit_icon_refresh_updates_dialog_from_background_worker(self) -> None:
        main_thread = threading.get_ident()
        fetch_thread: list[int] = []
        loop = QEventLoop()
        host = _RefreshHost()
        dialog = _RefreshDialog(loop)

        def fake_download(_target: str) -> str:
            fetch_thread.append(threading.get_ident())
            return "refreshed-icon.png"

        with patch("ui.main_window.download_favicon", side_effect=fake_download):
            dialog.set_icon_refreshing(True)
            MainWindow._on_edit_icon_refresh_requested(
                host,
                dialog,
                "launcher-id",
                "https://example.com",
            )
            QTimer.singleShot(3_000, loop.quit)
            loop.exec()
            self.assertTrue(QThreadPool.globalInstance().waitForDone(1_000))

        self.assertNotEqual(fetch_thread[0], main_thread)
        self.assertEqual(
            dialog.result,
            ("https://example.com", "refreshed-icon.png"),
        )
        self.assertEqual(dialog.refreshing, [True, False])
        self.assertEqual(host.status, "Icon downloaded. Save changes to apply it.")
        self.assertNotIn("launcher-id", host._edit_icon_refreshes)

    def test_missing_automatic_favicon_shows_status_warning(self) -> None:
        task = _FaviconFetch(
            "launcher-id",
            "Example",
            "https://example.com",
        )
        host = _AutoFetchHost(task)

        with patch("ui.main_window.show_error_dialog") as show_dialog:
            MainWindow._on_favicon_fetched(host, "launcher-id", "", "")

        self.assertIn("⚠", host.status)
        self.assertIn("No website icon found for ‘Example’", host.status)
        self.assertIn("using launcher initials", host.status)
        self.assertEqual(host.status_options, {"ttl": 6_000})
        show_dialog.assert_called_once_with(
            parent=host.canvas,
            title="No website icon found",
            detail="‘Example’ will use its initials instead.",
        )

    def test_missing_refreshed_favicon_shows_status_warning(self) -> None:
        host = _RefreshHost()
        dialog = _RefreshDialog(QEventLoop())
        host._edit_icon_refreshes["launcher-id"] = (
            _FaviconFetch("launcher-id", "Launcher", "https://example.com"),
            dialog,
        )

        with patch("ui.main_window.show_error_dialog") as show_dialog:
            MainWindow._on_edit_icon_refresh_fetched(
                host,
                "launcher-id",
                "",
                "",
            )

        self.assertIn("⚠", host.status)
        self.assertIn("No usable website icon", host.status)
        self.assertEqual(dialog.refreshing, [False])
        show_dialog.assert_called_once_with(
            parent=dialog,
            title="No website icon found",
            detail="This website does not provide a usable icon.",
        )

    def test_context_menu_refresh_saves_icon_in_background(self) -> None:
        main_thread = threading.get_ident()
        fetch_thread: list[int] = []
        loop = QEventLoop()
        host = _LauncherRefreshHost(loop)
        launcher = host._all_launchers[0]

        def fake_download(_target: str) -> str:
            fetch_thread.append(threading.get_ident())
            return "refreshed-icon.png"

        with patch("ui.main_window.download_favicon", side_effect=fake_download):
            MainWindow._on_launcher_icon_refresh_requested(host, launcher)
            QTimer.singleShot(3_000, loop.quit)
            loop.exec()
            self.assertTrue(QThreadPool.globalInstance().waitForDone(1_000))

        self.assertNotEqual(fetch_thread[0], main_thread)
        self.assertEqual(
            host._storage.update,
            ("launcher-id", {"icon": "refreshed-icon.png"}),
        )
        self.assertTrue(host.reloaded)
        self.assertEqual(host.status, "Website icon refreshed for ‘Example’.")
        self.assertNotIn("launcher-id", host._launcher_icon_refreshes)


if __name__ == "__main__":
    unittest.main()
