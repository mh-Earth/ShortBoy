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

from ui.main_window import _FaviconFetch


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


if __name__ == "__main__":
    unittest.main()
