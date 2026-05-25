"""
ui/error_toast.py
A brief, self-dismissing error notification that floats over the grid.
Used for launch errors so we don't interrupt flow with a blocking dialog.
"""
from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve, QPoint, QPropertyAnimation,
    QSize, Qt, QTimer, Property,
)
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget, QSizePolicy

from utils.constants import (
    DUR_TOAST_IN, DUR_TOAST_LIFE,
    ERROR_BG, ERROR_BORDER, ERROR_TEXT,
)

_BG       = QColor(ERROR_BG)
_BORDER   = QColor(ERROR_BORDER)
_ICON_CLR = QColor(ERROR_TEXT)
_TITLE    = QColor("#E8A0A0")
_BODY     = QColor("#A06060")
_RADIUS   = 10
_AUTO_CLOSE = DUR_TOAST_LIFE


class ErrorToast(QWidget):
    """
    Frameless, semi-transparent toast that appears at the bottom of *parent*
    and auto-dismisses after ``_AUTO_CLOSE`` ms.

    Usage
    -----
    ErrorToast.show_in(parent, title, detail)
    """

    def __init__(self, parent: QWidget, title: str, detail: str = "") -> None:
        super().__init__(parent)
        self._title  = title
        self._detail = detail
        self._opacity: float = 0.0

        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.setAttribute(Qt.WA_StyledBackground, False)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.SubWindow)
        self.setCursor(Qt.PointingHandCursor)

        # Fade-in animation
        self._anim = QPropertyAnimation(self, b"toastOpacity", self)
        self._anim.setDuration(DUR_TOAST_IN)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

        # Auto-close timer
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)

    # ── Class-level factory ───────────────────────────────────────────────────

    @classmethod
    def show_in(cls, parent: QWidget, title: str, detail: str = "") -> "ErrorToast":
        toast = cls(parent, title, detail)
        toast._position_in_parent()
        toast.show()
        toast._fade_in()
        return toast

    # ── Animated opacity property ─────────────────────────────────────────────

    def _get_opacity(self) -> float:        return self._opacity
    def _set_opacity(self, v: float) -> None:
        self._opacity = v
        self.setWindowOpacity(v)
        self.update()

    toastOpacity = Property(float, _get_opacity, _set_opacity)

    # ── Geometry ──────────────────────────────────────────────────────────────

    def _position_in_parent(self) -> None:
        p = self.parent()
        if p is None:
            return
        pw, ph = p.width(), p.height()
        w = min(420, pw - 40)
        h = 70 if not self._detail else 88
        self.setFixedSize(w, h)
        x = (pw - w) // 2
        y = ph - h - 24
        self.move(x, y)

    # ── Animation helpers ─────────────────────────────────────────────────────

    def _fade_in(self) -> None:
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()
        self._timer.start(_AUTO_CLOSE)

    def _fade_out(self) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._opacity)
        self._anim.setEndValue(0.0)
        self._anim.finished.connect(self.deleteLater)
        self._anim.start()

    # ── Click to dismiss ──────────────────────────────────────────────────────

    def mousePressEvent(self, _) -> None:
        self._timer.stop()
        self._fade_out()

    # ── Paint ─────────────────────────────────────────────────────────────────

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        from PySide6.QtCore import QRectF
        rect = QRectF(self.rect().adjusted(1, 1, -1, -1))
        path = QPainterPath()
        path.addRoundedRect(rect, _RADIUS, _RADIUS)

        p.fillPath(path, _BG)
        p.setPen(QPen(_BORDER, 1.2))
        p.drawPath(path)

        # Icon column
        icon_x = int(rect.left()) + 16
        icon_y = int(rect.top())  + int(rect.height() / 2)
        p.setPen(_ICON_CLR)
        p.setFont(QFont("Segoe UI", 16))
        p.drawText(icon_x, icon_y + 6, "⚠")

        # Text column
        tx = icon_x + 30
        p.setPen(_TITLE)
        p.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
        p.drawText(tx, int(rect.top()) + 26, self._title)

        if self._detail:
            p.setPen(_BODY)
            p.setFont(QFont("Segoe UI", 9))
            # Clip long detail to one line
            fm   = p.fontMetrics()
            text = fm.elidedText(
                self._detail.split("\n")[0],
                Qt.ElideRight,
                int(rect.width()) - tx - 16,
            )
            p.drawText(tx, int(rect.top()) + 46, text)

        # Dismiss hint
        p.setPen(QColor("#502020"))
        p.setFont(QFont("Segoe UI", 8))
        p.drawText(
            int(rect.right()) - 60, int(rect.top()) + 16, "click to close"
        )
        p.end()

    def sizeHint(self) -> QSize:
        return QSize(400, 80)