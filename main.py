"""
main.py — Application entry point.

Responsibilities
----------------
- Bootstrap Qt application with correct hi-DPI and font settings.
- Load the global stylesheet.
- Configure root-level logging.
- Enforce single-instance via QLocalServer.
- Show the main window with a brief fade-in.
- Register cleanup hooks so exit is always clean.
"""
from __future__ import annotations

import logging
import os
import signal
import sys
from pathlib import Path

from PySide6.QtCore import QPropertyAnimation, QEasingCurve, QTimer
from PySide6.QtGui  import QFont
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtGui import QIcon
from ui.main_window        import MainWindow
from app_support import DUR_WINDOW_IN, SingleInstanceGuard, get_theme_manager
from storage.database_manager import DatabaseError

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

# ── Paths ─────────────────────────────────────────────────────────────────────
_ROOT = Path(__file__).parent
_QSS  = _ROOT / "assets" / "style.qss"


def _load_stylesheet(app: QApplication) -> None:
    if _QSS.exists():
        app.setStyleSheet(_QSS.read_text(encoding="utf-8"))
        log.debug("Stylesheet loaded from %s", _QSS)
    else:
        log.warning("Stylesheet not found at %s", _QSS)


def _fade_in(window: MainWindow, duration_ms: int = DUR_WINDOW_IN) -> None:
    window.setWindowOpacity(0.0)
    anim = QPropertyAnimation(window, b"windowOpacity", window)
    anim.setDuration(duration_ms)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.OutCubic)
    anim.start()


def _install_signal_handlers(app: QApplication) -> None:
    """
    Let Ctrl+C (SIGINT) and SIGTERM trigger a clean Qt shutdown.

    Qt's event loop blocks Python signal delivery by default; the periodic
    QTimer wakes it up every 200 ms so the signal handler can run.
    """
    def _handle(*_):
        log.info("Signal received — shutting down")
        app.quit()

    signal.signal(signal.SIGINT,  _handle)
    signal.signal(signal.SIGTERM, _handle)

    # Wake up the Python interpreter periodically so signals are processed
    wake = QTimer(app)
    wake.setInterval(200)
    wake.timeout.connect(lambda: None)
    wake.start()


def main() -> None:
    # ── Hi-DPI ────────────────────────────────────────────────────────────────
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "1")

    app = QApplication(sys.argv)
    app.setApplicationName("ShortBoy")
    app.setApplicationDisplayName("ShortBoy")
    app.setOrganizationName("ShortBoyApp")

    # Prevent Qt from quitting when the last *visible* window closes —
    # the app lives in the tray and may have no visible windows intentionally.
    app.setQuitOnLastWindowClosed(False)

    # ── Font ──────────────────────────────────────────────────────────────────
    font = QFont("Segoe UI", 10)
    font.setHintingPreference(QFont.PreferFullHinting)
    app.setFont(font)

    # ── Bootstrap theme (dark by default; MainWindow reloads saved theme) ──────
    get_theme_manager().load_theme("dark", app)
    _install_signal_handlers(app)

    # ── Single-instance guard ─────────────────────────────────────────────────
    guard = SingleInstanceGuard(app)
    if not guard.try_acquire():
        log.info("Secondary instance detected — forwarding show request")
        sys.exit(0)

    # ── Main window ───────────────────────────────────────────────────────────
    try:
        window = MainWindow()
    except DatabaseError as exc:
        log.exception("Could not initialize the application database")
        QMessageBox.critical(
            None,
            "Database Error",
            f"ShortBoy could not read its database:\n\n{exc}",
        )
        guard.release()
        sys.exit(1)
    # set app icon for the taskbar (also picked up by PyInstaller as the .exe icon)
    window.setWindowIcon(QIcon(str(_ROOT / "icon.ico")))

    # Secondary instance pings → show our window
    guard.show_requested.connect(window._on_tray_show)

    # Clean teardown on any exit path (Ctrl+C, SIGTERM, tray Exit, etc.)
    app.aboutToQuit.connect(guard.release)
    app.aboutToQuit.connect(window._on_tray_quit)

    window.show()
    _fade_in(window)

    log.info("ShortBoy started")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
