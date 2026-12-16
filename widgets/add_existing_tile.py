"""Grid action tile for assigning an existing launcher to the active category."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QSizePolicy

from app_support import get_config, get_theme_manager


class AddExistingTile(QAbstractButton):
    existing_requested: Signal = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        cfg = get_config()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(cfg.tile_abs_min, cfg.tile_abs_min)
        self.setMaximumHeight(cfg.tile_pref_h)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self.setToolTip("Move an existing launcher into this category")
        self.clicked.connect(self.existing_requested)
        self._hovered = False
        self._show_label = True

    def set_label_visible(self, visible: bool) -> None:
        self._show_label = visible
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        try:
            theme = get_theme_manager()
            cfg = get_config()
            rect = QRectF(self.rect().adjusted(1, 1, -1, -1))
            width, height = rect.width(), rect.height()
            radius = float(theme.get_int("button-radius", 14))
            accent = theme.get_color("accent")

            path = QPainterPath()
            path.addRoundedRect(rect, radius, radius)
            background = theme.get_color(
                "add-bg-hover" if self._hovered else "add-bg"
            )
            border = QColor(accent if self._hovered else theme.get_color("add-border"))
            painter.fillPath(path, background)
            pen = QPen(border, 1.5)
            pen.setStyle(Qt.SolidLine if self._hovered else Qt.DashLine)
            if not self._hovered:
                pen.setDashPattern([5, 4])
            painter.setPen(pen)
            painter.drawPath(path)

            font = QFont(theme.get_var("font-family", "Segoe UI"),
                         cfg.label_size, QFont.Medium)
            metrics = QFontMetrics(font)
            diameter = int(min(width, height) * cfg.icon_ratio)
            diameter = max(cfg.tile_abs_min // 2, min(diameter, cfg.icon_max_px))
            label_visible = (
                self._show_label
                and height >= diameter + 5 + metrics.height() + 16
            )
            label_height = metrics.height() if label_visible else 0
            icon_y = rect.top() + max(
                8, (height - diameter - label_height) // 2
            )
            icon_rect = QRectF(
                rect.center().x() - diameter / 2,
                icon_y,
                diameter,
                diameter,
            )

            fill = QColor(accent)
            fill.setAlpha(100 if self._hovered else 45)
            painter.setPen(Qt.NoPen)
            painter.setBrush(fill)
            painter.drawEllipse(icon_rect)
            ring = QColor(accent)
            ring.setAlpha(210 if self._hovered else 120)
            painter.setPen(QPen(ring, 1.2))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(icon_rect.adjusted(.6, .6, -.6, -.6))

            painter.setFont(QFont("Segoe UI", max(cfg.label_size, diameter // 2)))
            painter.setPen(accent)
            painter.drawText(icon_rect, Qt.AlignCenter, "↪")

            if label_visible:
                painter.setFont(font)
                painter.setPen(theme.get_color("text-secondary"))
                label_rect = QRectF(
                    rect.left() + 8,
                    icon_y + diameter + 5,
                    width - 16,
                    label_height,
                )
                painter.drawText(label_rect, Qt.AlignCenter, "Add Existing")
        finally:
            painter.end()
