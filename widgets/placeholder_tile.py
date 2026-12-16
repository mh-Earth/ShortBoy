"""
widgets/placeholder_tile.py
Empty grid cell — dashed border, '+' glyph, animated hover.
All colours read from the active theme at paint time.
"""
from __future__ import annotations

from PySide6.QtCore    import Property, QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt
from PySide6.QtGui     import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QSizePolicy

from app_support import CARD_RADIUS, DUR_HOVER, get_theme_manager


def _lerp(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        int(a.red()   + (b.red()   - a.red())   * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue()  + (b.blue()  - a.blue())  * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


class PlaceholderTile(QAbstractButton):
    """Empty slot — dashed border, centred '+' glyph, smooth hover animation."""

    def __init__(self, row: int = 0, col: int = 0, parent=None) -> None:
        super().__init__(parent)
        self.row = row
        self.col = col

        self._t: float = 0.0
        self._anim = QPropertyAnimation(self, b"hoverProgress", self)
        self._anim.setDuration(DUR_HOVER)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(56, 56)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)

    def _get_t(self) -> float:           return self._t
    def _set_t(self, v: float) -> None:  self._t = v; self.update()
    hoverProgress = Property(float, _get_t, _set_t)

    def enterEvent(self, e) -> None:
        self._anim.stop(); self._anim.setStartValue(self._t)
        self._anim.setEndValue(1.0); self._anim.start()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self._anim.stop(); self._anim.setStartValue(self._t)
        self._anim.setEndValue(0.0); self._anim.start()
        super().leaveEvent(e)

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        try:
            tm     = get_theme_manager()
            bg_r   = tm.get_color("placeholder-bg")
            bg_h   = tm.get_color("button-bg")
            bd_r   = tm.get_color("placeholder-border")
            bd_h   = tm.get_color("button-border")
            plus_r = tm.get_color("placeholder-plus")
            plus_h = tm.get_color("button-border")
            radius = float(tm.get_int("button-radius", CARD_RADIUS))

            t    = self._t
            rect = QRectF(self.rect().adjusted(1, 1, -1, -1))
            w, h = rect.width(), rect.height()

            path = QPainterPath()
            path.addRoundedRect(rect, radius, radius)
            p.fillPath(path, _lerp(bg_r, bg_h, t))

            pen = QPen(_lerp(bd_r, bd_h, t), 1.4)
            pen.setStyle(Qt.DashLine if t < 0.6 else Qt.SolidLine)
            if t < 0.6:
                pen.setDashPattern([4, 4])
            p.setPen(pen)
            p.drawPath(path)

            cx, cy = rect.center().x(), rect.center().y()
            arm = max(6.0, min(min(w, h) * 0.12, 13.0))
            p.setPen(QPen(_lerp(plus_r, plus_h, t), 1.5, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(int(cx - arm), int(cy), int(cx + arm), int(cy))
            p.drawLine(int(cx), int(cy - arm), int(cx), int(cy + arm))
        finally:
            p.end()

    def sizeHint(self) -> QSize:
        return QSize(120, 120)