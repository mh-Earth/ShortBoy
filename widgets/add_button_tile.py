"""
widgets/add_button_tile.py
Permanent "Add New Button" CTA tile.  Always occupies the next free slot.
"""
from __future__ import annotations

from PySide6.QtCore import (
    Property, QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, Signal,
)
from PySide6.QtGui  import (
    QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen,
)
from PySide6.QtWidgets import QAbstractButton, QSizePolicy

from app_support import (
    ACCENT, ACCENT_DIM, BG_CARD, BG_HOVER, BG_PRESS, BORDER_FAINT,
    CARD_RADIUS, DUR_HOVER, get_config, get_theme_manager,
)

_BG_REST  = QColor(BG_CARD)
_BG_HVR   = QColor(BG_HOVER)
_BG_PRE   = QColor(BG_PRESS)
_BD_REST  = QColor(BORDER_FAINT)
_BD_HVR   = QColor(ACCENT)
_ACCENT   = QColor(ACCENT)
_ACC_DIM  = QColor(ACCENT_DIM)


def _lerp(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        int(a.red()   + (b.red()   - a.red())   * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue()  + (b.blue()  - a.blue())  * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


class AddButtonTile(QAbstractButton):
    """
    Permanent CTA tile.  Emits *add_requested* on click.

    Visual language: indigo accent, dashed→solid border transition,
    filled circle with '+' glyph, "Add Button" label at bottom.
    """

    add_requested: Signal = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)

        self._t: float = 0.0
        self._anim = QPropertyAnimation(self, b"hoverProgress", self)
        self._anim.setDuration(DUR_HOVER)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

        cfg = get_config()
        self._show_label = True
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(cfg.tile_abs_min, cfg.tile_abs_min)
        self.setMaximumHeight(cfg.tile_pref_h)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self.setToolTip("Add a new launcher button  (Ctrl+N)")
        self.clicked.connect(self.add_requested)

    def set_label_visible(self, visible: bool) -> None:
        self._show_label = visible
        self.update()

    # ── Animated property ─────────────────────────────────────────────────────

    def _get_t(self) -> float:           return self._t
    def _set_t(self, v: float) -> None:  self._t = v; self.update()
    hoverProgress = Property(float, _get_t, _set_t)

    def enterEvent(self, e) -> None:
        self._anim_to(1.0); super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self._anim_to(0.0); super().leaveEvent(e)

    def _anim_to(self, end: float) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._t)
        self._anim.setEndValue(end)
        self._anim.start()

    # ── Paint ─────────────────────────────────────────────────────────────────

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        try:
            tm      = get_theme_manager()
            bg_rest = tm.get_color("add-bg")
            bg_hvr  = tm.get_color("add-bg-hover")
            bg_prs  = tm.get_color("button-bg-press")
            bd_rest = tm.get_color("add-border")
            bd_hvr  = tm.get_color("accent")
            accent  = tm.get_color("accent")
            radius  = float(tm.get_int("button-radius", CARD_RADIUS))

            t       = self._t
            pressed = self.isDown()
            rect    = QRectF(self.rect().adjusted(1, 1, -1, -1))
            w, h    = rect.width(), rect.height()

            # ── Card ─────────────────────────────────────────────────────────
            path = QPainterPath()
            path.addRoundedRect(rect, radius, radius)
            p.fillPath(path, _lerp(bg_rest, bg_prs if pressed else bg_hvr, t))

            if t > 0.01:
                grad = QLinearGradient(0, rect.top(), 0, rect.top() + h * 0.55)
                c0 = QColor(accent); c0.setAlpha(int(18 * t))
                c1 = QColor(accent); c1.setAlpha(0)
                grad.setColorAt(0, c0); grad.setColorAt(1, c1)
                p.fillPath(path, grad)

            pen = QPen(_lerp(bd_rest, bd_hvr, t), 1.5)
            pen.setStyle(Qt.DashLine if t < 0.45 else Qt.SolidLine)
            if t < 0.45:
                pen.setDashPattern([5, 4])
            p.setPen(pen)
            p.drawPath(path)

            # ── '+' icon ──────────────────────────────────────────────────────
            cfg     = get_config()
            font = QFont(tm.get_var("font-family", "Segoe UI"),
                         cfg.label_size, QFont.Medium)
            metrics = QFontMetrics(font)
            cx = rect.left() + w / 2
            d = int(min(w, h) * cfg.icon_ratio)
            d = max(cfg.tile_abs_min // 2, min(d, cfg.icon_max_px))
            label_visible = (
                self._show_label
                and h >= d + 5 + metrics.height() + 16
            )
            label_h = metrics.height() if label_visible else 0
            icon_y = rect.top() + max(8, (h - d - label_h) // 2)
            cy = icon_y + d / 2
            cr = QRectF(cx - d / 2, icon_y, d, d)

            cbg = QColor(accent); cbg.setAlpha(int(45 + 55 * t))
            p.setPen(Qt.NoPen); p.setBrush(cbg)
            p.drawEllipse(cr)

            ring = QColor(accent); ring.setAlpha(int(90 + 90 * t))
            p.setPen(QPen(ring, 1.2)); p.setBrush(Qt.NoBrush)
            p.drawEllipse(cr.adjusted(.6, .6, -.6, -.6))

            arm   = d * 0.25
            thick = max(1.5, d * 0.07)
            plus  = QColor(accent); plus.setAlpha(int(160 + 90 * t))
            p.setPen(QPen(plus, thick, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(int(cx - arm), int(cy), int(cx + arm), int(cy))
            p.drawLine(int(cx), int(cy - arm), int(cx), int(cy + arm))

            # ── Label ─────────────────────────────────────────────────────────
            p.setPen(_lerp(
                tm.get_color("text-muted"),
                tm.get_color("text-secondary"),
                t,
            ))
            if label_visible:
                p.setFont(font)
                lbl = QRectF(
                    rect.left() + 8, icon_y + d + 5, w - 16, label_h
                )
                p.drawText(lbl, Qt.AlignCenter, "Add Button")
        finally:
            p.end()

    def sizeHint(self) -> QSize:
        cfg = get_config()
        return QSize(cfg.tile_pref_w, cfg.tile_pref_h)