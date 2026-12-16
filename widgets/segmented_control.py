"""
widgets/segmented_control.py

Reusable horizontal segmented control — a group of mutually-exclusive buttons
styled as a pill selector.  Used in the Settings dialog and elsewhere.

Usage
-----
    ctrl = SegmentedControl([
        ("Small",  "small"),
        ("Medium", "medium"),
        ("Large",  "large"),
    ])
    ctrl.set_value("medium")
    ctrl.value_changed.connect(lambda v: print("selected:", v))
"""
from __future__ import annotations

from PySide6.QtCore    import Qt, Signal
from PySide6.QtGui     import QColor, QPainter, QPainterPath, QPen, QFont
from PySide6.QtWidgets import (
    QAbstractButton, QHBoxLayout, QSizePolicy, QWidget,
)

from app_support import ACCENT, get_theme_manager


# ── Individual segment button ─────────────────────────────────────────────────

class _SegButton(QAbstractButton):
    """A single toggle segment — custom painted, no QSS dependency."""

    def __init__(self, label: str, value: str,
                 position: str = "middle",        # "left" | "middle" | "right"
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._label    = label
        self._value    = value
        self._position = position
        self._hovered  = False

        self.setCheckable(True)
        self.setFixedHeight(32)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)

    @property
    def value(self) -> str:
        return self._value

    def enterEvent(self, e) -> None: self._hovered = True;  self.update(); super().enterEvent(e)
    def leaveEvent(self, e) -> None: self._hovered = False; self.update(); super().leaveEvent(e)

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        try:
            from PySide6.QtCore import QRectF
            act = self.isChecked()
            hvr = self._hovered and not act
            r   = QRectF(self.rect().adjusted(1, 1, -1, -1))

            # Simple rounded rect — safe on all platforms including offscreen
            path = QPainterPath()
            path.addRoundedRect(r, 7.0, 7.0)

            theme = get_theme_manager()
            # Background
            bg = QColor(theme.get_var("accent-dim", "#23264A")) if act else QColor(
                theme.get_var(
                    "button-bg-hover" if hvr else "button-bg",
                    "#1F1F30" if hvr else "#16161F",
                )
            )
            p.fillPath(path, bg)

            # Border
            bd = QColor(
                theme.get_var("accent", ACCENT)
                if act
                else theme.get_var("button-border", "#252535")
            )
            bd.setAlpha(220 if act else 120)
            p.setPen(QPen(bd, 1.2))
            p.drawPath(path)

            # Label
            txt = QColor(
                theme.get_var(
                    "accent" if act else "text-primary" if hvr else "text-secondary",
                    ACCENT if act else "#E2E2F2" if hvr else "#9898B2",
                )
            )
            p.setPen(txt)
            p.setFont(QFont("Segoe UI", 10, QFont.DemiBold if act else QFont.Normal))
            p.drawText(self.rect(), Qt.AlignCenter, self._label)
        finally:
            p.end()


# ── Segmented control container ───────────────────────────────────────────────

class SegmentedControl(QWidget):
    """
    Horizontal pill of mutually-exclusive toggle buttons.

    Parameters
    ----------
    options : list of (label, value) tuples
    """

    value_changed: Signal = Signal(str)   # emits the value string of the newly selected option

    def __init__(
        self,
        options: list[tuple[str, str]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._buttons: list[_SegButton] = []
        self._value: str = options[0][1] if options else ""

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        n = len(options)
        for i, (label, value) in enumerate(options):
            pos = "left" if i == 0 else ("right" if i == n - 1 else "middle")
            btn = _SegButton(label, value, position=pos, parent=self)
            btn.clicked.connect(lambda checked, b=btn: self._on_button_clicked(b))
            self._buttons.append(btn)
            lay.addWidget(btn)

        self.setFixedHeight(34)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        # Select first option by default
        if self._buttons:
            self._buttons[0].setChecked(True)

        get_theme_manager().theme_changed.connect(self._on_theme_changed)

    # ── Public API ────────────────────────────────────────────────────────────

    def value(self) -> str:
        return self._value

    def set_value(self, value: str, emit: bool = False) -> None:
        """Select the button whose value matches *value*. Silently if emit=False."""
        for btn in self._buttons:
            is_match = btn.value == value
            btn.setChecked(is_match)
            if is_match:
                self._value = value
        if emit:
            self.value_changed.emit(self._value)

    def option_labels(self) -> list[str]:
        return [b._label for b in self._buttons]

    # ── Internals ─────────────────────────────────────────────────────────────

    def _on_button_clicked(self, clicked: _SegButton) -> None:
        """Enforce mutual exclusivity and emit signal."""
        for btn in self._buttons:
            btn.setChecked(btn is clicked)
        if self._value != clicked.value:
            self._value = clicked.value
            self.value_changed.emit(self._value)

    def _on_theme_changed(self, _theme_id: str) -> None:
        for button in self._buttons:
            button.update()