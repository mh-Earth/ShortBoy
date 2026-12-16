import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QDialog, QFrame

from dialogs.window_drag import enable_window_drag


class WindowDragTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_dragging_header_moves_frameless_window(self) -> None:
        window = QDialog()
        window.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        window.resize(200, 100)
        handle = QFrame(window)
        handle.setGeometry(0, 0, 200, 30)
        drag_filter = enable_window_drag(window, handle)
        window.move(100, 100)
        window.show()
        self.app.processEvents()
        old_position = window.pos()

        press_global = handle.mapToGlobal(QPoint(10, 10))
        press = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPoint(10, 10),
            press_global,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(handle, press)

        delta = QPoint(40, 25)
        move_global = press_global + delta
        move = QMouseEvent(
            QEvent.Type.MouseMove,
            handle.mapFromGlobal(move_global),
            move_global,
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(handle, move)
        self.app.processEvents()

        self.assertEqual(window.pos(), old_position + delta)
        window.close()
        drag_filter.deleteLater()


if __name__ == "__main__":
    unittest.main()
