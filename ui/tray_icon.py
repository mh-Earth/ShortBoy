"""
ui/tray_icon.py
Windows system-tray integration — icon, menu, signals, clean exit.

Menu layout
-----------
  LAUNCHER                     ← app header (disabled)
  ─────────────────────────────
  [▣] Show Launcher
  ─────────────────────────────
  [↻] Recent Launchers  ►
       🌐  GitHub
       🖥  VS Code
       (No recent launches)
  ─────────────────────────────
  [✕] Exit

Signals
-------
show_requested    — restore / focus the main window
quit_requested    — full application exit
launch_requested  — user clicked a recent item (carries launcher data dict)
"""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore  import QRectF, Qt, Signal
from PySide6.QtGui   import (
    QColor, QFont, QIcon, QPainter, QPainterPath, QPixmap,
)
from PySide6.QtWidgets import QMenu, QSystemTrayIcon, QWidget

from utils.constants import ACCENT, BG_CARD, BORDER_NORMAL

log = logging.getLogger(__name__)

# ── Menu stylesheet ────────────────────────────────────────────────────────────
_MENU_QSS = f"""
QMenu {{
    background-color: {BG_CARD};
    border: 1px solid {BORDER_NORMAL};
    border-radius: 10px;
    padding: 5px 4px;
}}
/* Standard items */
QMenu::item {{
    padding: 7px 32px 7px 10px;
    border-radius: 6px;
    font-size: 12px;
    font-family: "Segoe UI", sans-serif;
    color: #A8A8C8;
    min-width: 180px;
}}
QMenu::item:selected {{
    background-color: #252540;
    color: #E0E0F8;
}}
QMenu::item:disabled {{
    color: #383850;
    background-color: transparent;
}}
/* App-header item */
QMenu::item#appHeader {{
    font-size: 10px;
    font-weight: 600;
    color: #404058;
    letter-spacing: 0.6px;
    padding: 5px 10px 5px 10px;
    min-height: 18px;
}}
/* Exit item */
QMenu::item#exitAction:selected {{
    background-color: #2C1616;
    color: #F08080;
}}
/* Submenu arrow */
QMenu::item:has-submenu {{
    padding-right: 22px;
}}
QMenu::right-arrow {{
    width: 7px;
    height: 7px;
    right: 8px;
}}
/* Icon column */
QMenu::icon {{
    padding-left: 4px;
    width: 14px;
    height: 14px;
}}
/* Separators */
QMenu::separator {{
    height: 1px;
    background: #222236;
    margin: 4px 8px;
}}
"""

# Optional override: drop a 32×32 or 64×64 PNG here
_ICON_PATH = Path(__file__).parent.parent / "assets" / "tray_icon.png"


# ─────────────────────────────────────────────────────────────────────────────

class TrayIcon(QSystemTrayIcon):
    """
    System-tray icon with a context menu.

    Call ``hide_and_cleanup()`` before QApplication.quit() so the OS removes
    the icon immediately rather than leaving a ghost icon until hover.
    """

    show_requested  : Signal = Signal()
    quit_requested  : Signal = Signal()
    launch_requested: Signal = Signal(dict)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(_resolve_icon(), parent)

        self._recent_menu: QMenu | None = None
        self._alive = True                  # guards against post-cleanup calls

        self.setToolTip("ShortBoy")
        self._build_menu()
        self.activated.connect(self._on_activated)
        self.messageClicked.connect(self.show_requested)   # balloon click → show
        self.show()

    # ── Menu construction ─────────────────────────────────────────────────────

    def _build_menu(self) -> None:
        menu = QMenu()
        menu.setStyleSheet(_MENU_QSS)

        # App header (non-interactive)
        hdr = menu.addAction("SHORTBOY")
        hdr.setObjectName("appHeader")
        hdr.setEnabled(False)

        menu.addSeparator()

        # Show Launcher
        act_show = menu.addAction("  Show ShortBoy")
        act_show.setIcon(_make_icon("#5E6AD2", "grid"))
        act_show.setToolTip("Bring ShortBoy to the front")
        act_show.triggered.connect(self._on_show)

        menu.addSeparator()

        # Recent Launchers submenu
        self._recent_menu = QMenu("  Recent")
        self._recent_menu.setIcon(_make_icon("#8080B0", "clock"))
        self._recent_menu.setStyleSheet(_MENU_QSS)
        self._populate_recent_menu([])
        menu.addMenu(self._recent_menu)

        menu.addSeparator()

        # Exit
        act_exit = menu.addAction("  Exit")
        act_exit.setObjectName("exitAction")
        act_exit.setIcon(_make_icon("#C05050", "x"))
        act_exit.setToolTip("Quit ShortBoy")
        act_exit.triggered.connect(self._on_exit)

        self.setContextMenu(menu)

    # ── Recent launchers ──────────────────────────────────────────────────────

    def update_recents(self, launchers: list[dict]) -> None:
        """Rebuild the Recent submenu. Safe to call at any time."""
        if not self._alive or self._recent_menu is None:
            return
        self._populate_recent_menu(launchers)

    def _populate_recent_menu(self, launchers: list[dict]) -> None:
        menu = self._recent_menu
        menu.clear()

        if not launchers:
            act = menu.addAction("  No recent launches")
            act.setEnabled(False)
            return

        for launcher in launchers:
            label    = launcher.get("label", "?")
            ltype    = launcher.get("type", "url")
            icon_chr = "🌐" if ltype == "url" else "🖥"
            act      = menu.addAction(f"{icon_chr}  {label}")
            # Capture value in default arg to avoid late-binding bug
            data = dict(launcher)
            act.triggered.connect(
                lambda checked=False, d=data: self.launch_requested.emit(d)
            )

    # ── Cleanup ───────────────────────────────────────────────────────────────

    def hide_and_cleanup(self) -> None:
        """
        Remove the tray icon from the OS taskbar and disconnect signals.

        Must be called before QApplication.quit() so the icon disappears
        immediately rather than lingering as a ghost until the user hovers.
        """
        if not self._alive:
            return
        self._alive = False

        try:
            self.hide()                     # remove from OS tray immediately
            menu = self.contextMenu()
            if menu:
                menu.clear()
            self.setContextMenu(None)
        except Exception as exc:            # never let cleanup crash the exit
            log.warning("TrayIcon.hide_and_cleanup: %s", exc)

    # ── Activation handler ────────────────────────────────────────────────────

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if not self._alive:
            return
        if reason in (QSystemTrayIcon.DoubleClick, QSystemTrayIcon.Trigger):
            self.show_requested.emit()

    # ── Slot guards ───────────────────────────────────────────────────────────

    def _on_show(self) -> None:
        if self._alive:
            self.show_requested.emit()

    def _on_exit(self) -> None:
        if self._alive:
            self.quit_requested.emit()

    # ── Notifications ─────────────────────────────────────────────────────────

    def notify(self, title: str, message: str, duration_ms: int = 3_000) -> None:
        """Show a native balloon notification (Windows) / libnotify (Linux)."""
        if not self._alive:
            return
        self.showMessage(
            title, message,
            QSystemTrayIcon.MessageIcon.Information,
            duration_ms,
        )


# ── Icon factories ────────────────────────────────────────────────────────────

def _resolve_icon() -> QIcon:
    """File icon if available, else generate programmatically."""
    if _ICON_PATH.exists():
        icon = QIcon(str(_ICON_PATH))
        if not icon.isNull():
            return icon
    return _generate_tray_icon()


def _generate_tray_icon(size: int = 64) -> QIcon:
    """
    Programmatic tray icon:
    accent-coloured rounded square with a 3×2 white tile grid.
    """
    px = QPixmap(size, size)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)

    pad  = size * 0.04
    bg   = QPainterPath()
    bg.addRoundedRect(
        QRectF(pad, pad, size - pad * 2, size - pad * 2),
        size * 0.22, size * 0.22,
    )
    p.fillPath(bg, QColor(ACCENT))

    cols, rows = 3, 2
    margin     = size * 0.20
    spacing    = size * 0.07
    cell_w     = (size - margin * 2 - spacing * (cols - 1)) / cols
    cell_h     = (size - margin * 2 - spacing * (rows - 1)) / rows
    radius     = cell_w * 0.28

    p.setPen(Qt.NoPen)
    n = cols * rows
    for i in range(n):
        row, col = divmod(i, cols)
        x = margin + col * (cell_w + spacing)
        y = margin + row * (cell_h + spacing)
        alpha = 90 if i == n - 1 else 210   # last tile dimmer = "add" slot
        p.setBrush(QColor(255, 255, 255, alpha))
        p.drawRoundedRect(QRectF(x, y, cell_w, cell_h), radius, radius)

    p.end()
    return QIcon(px)


def _make_icon(color_hex: str, shape: str = "circle", size: int = 14) -> QIcon:
    """
    Generate a tiny coloured QIcon for menu items.

    shape — one of: "grid", "clock", "x", "circle"
    """
    px = QPixmap(size, size)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(color_hex)
    p.setPen(Qt.NoPen)

    h = size / 2

    if shape == "grid":
        # 2×2 dots
        p.setBrush(c)
        d = size * 0.3
        g = size * 0.12
        for r in range(2):
            for col in range(2):
                x = g + col * (d + g)
                y = g + r   * (d + g)
                p.drawRoundedRect(QRectF(x, y, d, d), d * 0.25, d * 0.25)

    elif shape == "clock":
        # Circle outline + two hands
        pen_c = QColor(color_hex)
        pen_c.setAlpha(200)
        from PySide6.QtGui import QPen
        p.setPen(QPen(pen_c, size * 0.1))
        p.setBrush(Qt.NoBrush)
        inset = size * 0.1
        p.drawEllipse(QRectF(inset, inset, size - inset * 2, size - inset * 2))
        # Hour hand (short, pointing up-right)
        p.drawLine(int(h), int(h), int(h + size * 0.18), int(h - size * 0.18))
        # Minute hand (long, pointing up)
        p.drawLine(int(h), int(h), int(h), int(size * 0.15))
        p.setPen(Qt.NoPen)

    elif shape == "x":
        from PySide6.QtGui import QPen
        pen_x = QColor(color_hex); pen_x.setAlpha(220)
        p.setPen(QPen(pen_x, size * 0.15, Qt.SolidLine, Qt.RoundCap))
        m = size * 0.2
        p.drawLine(int(m), int(m), int(size - m), int(size - m))
        p.drawLine(int(size - m), int(m), int(m), int(size - m))
        p.setPen(Qt.NoPen)

    else:  # circle
        c.setAlpha(200)
        p.setBrush(c)
        m = size * 0.15
        p.drawEllipse(QRectF(m, m, size - m * 2, size - m * 2))

    p.end()
    return QIcon(px)