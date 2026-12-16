"""
widgets/launcher_button.py
Reusable launcher tile — icon, label, hover animation, drag-and-drop.

Visual states
-------------
- Rest        : dark card, muted text, accent initial circle
- Hover       : lighter card, brighter text, accent border + top glow
- Pressed     : darkest card
- Dragging    : tile dims to 32 % opacity (source indicator)
- Drop-target : bright accent border + tint (target indicator)

Signals
-------
launch_requested(dict)   — left-click: launch the target
edit_requested(dict)     — context-menu → Edit
delete_requested(dict)   — context-menu → Delete
swap_requested(str, str) — drag-drop completed: (source_id, target_id)
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    Property, QEasingCurve, QMimeData, QPoint,
    QPropertyAnimation, QRectF, QSize, Qt, Signal,
)
from PySide6.QtGui import (
    QColor, QDrag, QFont, QFontMetrics,
    QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
)
from PySide6.QtWidgets import QAbstractButton, QApplication, QMenu, QSizePolicy

from app_support import (
    BUTTON_ACCENTS, DUR_HOVER, get_config, get_theme_manager,
)

# ── Per-button accent palette (kept hardcoded — each button's own identity) ───

# ── Context-menu stylesheet ───────────────────────────────────────────────────
_MENU_QSS = """
QMenu {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 1,
        stop: 0 {{menu-bg}}, stop: 1 {{button-bg}}
    );
    border: 1px solid {{menu-border}};
    border-radius: 10px;
    padding: 5px 4px;
}
QMenu::item {
    padding: 7px 28px 7px 14px;
    border-radius: 6px;
    font-size: 12px;
    color: {{text-secondary}};
    min-width: 130px;
}
QMenu::item:selected { background: {{menu-hover}}; color: {{text-primary}}; }
QMenu::item:disabled { color: {{text-disabled}}; }
QMenu::item#deleteAction:selected { background-color: #3A2429; color: #FF9B9B; }
QMenu::separator { height: 1px; background: {{input-border}}; margin: 4px 8px; }
"""


# ── Helpers ───────────────────────────────────────────────────────────────────

def _accent_for(label: str) -> QColor:
    """Deterministic accent colour from the palette, keyed by label."""
    idx = int(hashlib.md5(label.encode()).hexdigest(), 16) % len(BUTTON_ACCENTS)
    return QColor(BUTTON_ACCENTS[idx])


def _lerp(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        int(a.red()   + (b.red()   - a.red())   * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue()  + (b.blue()  - a.blue())  * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


# ── Widget ────────────────────────────────────────────────────────────────────

class LauncherButton(QAbstractButton):

    launch_requested: Signal = Signal(dict)
    edit_requested  : Signal = Signal(dict)
    delete_requested: Signal = Signal(dict)
    icon_refresh_requested: Signal = Signal(dict)
    swap_requested  : Signal = Signal(str, str)   # (source_id, target_id)

    def __init__(self, data: dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self._data   : dict[str, Any] = {}
        self._pixmap : QPixmap | None = None
        self._accent : QColor = QColor(BUTTON_ACCENTS[0])
        self._show_label = True

        # Hover animation (0.0 = rest, 1.0 = hovered)
        self._hover_t: float = 0.0
        self._anim = QPropertyAnimation(self, b"hoverProgress", self)
        self._anim.setDuration(DUR_HOVER)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

        # Drag state
        self._drag_start_pos : QPoint | None = None
        self._is_dragging    : bool = False
        self._is_drop_target : bool = False

        cfg = get_config()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(cfg.tile_abs_min, cfg.tile_abs_min)
        self.setMaximumHeight(cfg.tile_pref_h)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self.setAcceptDrops(True)

        self.set_data(data)
        self.clicked.connect(self._on_clicked)

    # ── Public API ────────────────────────────────────────────────────────────

    def set_data(self, data: dict[str, Any]) -> None:
        """Update display — accepts partial dicts, missing keys are preserved."""
        self._data.update(data)
        label = self._data.get("label", "")
        self._accent = _accent_for(label) if label else QColor(BUTTON_ACCENTS[0])
        self._pixmap = self._load_pixmap(self._data.get("icon", ""))
        self.setToolTip(f"{label}\n{self._data.get('target', '')}")
        self.update()

    def data(self) -> dict[str, Any]:
        return dict(self._data)

    def set_label_visible(self, visible: bool) -> None:
        self._show_label = visible
        self.update()

    # ── Animated property ─────────────────────────────────────────────────────

    def _get_hp(self) -> float:           return self._hover_t
    def _set_hp(self, v: float) -> None:  self._hover_t = v; self.update()
    hoverProgress = Property(float, _get_hp, _set_hp)

    # ── Mouse / hover events ──────────────────────────────────────────────────

    def enterEvent(self, e) -> None:
        self._animate_to(1.0); super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self._animate_to(0.0); super().leaveEvent(e)

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.LeftButton:
            self._drag_start_pos = e.position().toPoint()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        if (e.buttons() & Qt.LeftButton) and self._drag_start_pos is not None:
            dist = (e.position().toPoint() - self._drag_start_pos).manhattanLength()
            if dist >= QApplication.startDragDistance():
                self._drag_start_pos = None
                self.setDown(False)      # cancel pending click
                self._start_drag()
                return
        super().mouseMoveEvent(e)

    # ── Drag source ───────────────────────────────────────────────────────────

    def _start_drag(self) -> None:
        launcher_id = self._data.get("id", "")
        if not launcher_id:
            return

        ghost = self.grab().scaled(
            int(self.width() * 0.88), int(self.height() * 0.88),
            Qt.KeepAspectRatio, Qt.SmoothTransformation,
        )

        mime = QMimeData()
        mime.setData(
            "application/x-shortboy-launcher",
            launcher_id.encode("utf-8"),
        )

        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(ghost)
        drag.setHotSpot(QPoint(ghost.width() // 2, ghost.height() // 2))

        self._is_dragging = True
        self._anim.stop(); self._hover_t = 0.0
        self.update()

        drag.exec(Qt.MoveAction)   # blocks until released

        self._is_dragging = False
        self.update()

    # ── Drop target ───────────────────────────────────────────────────────────

    def dragEnterEvent(self, e) -> None:
        mime = e.mimeData()
        source_id = bytes(
            mime.data("application/x-shortboy-launcher")
        ).decode("utf-8", errors="replace")
        if source_id and source_id != self._data.get("id"):
            e.acceptProposedAction()
            self._is_drop_target = True
            self.update()
        else:
            e.ignore()

    def dragLeaveEvent(self, e) -> None:
        self._is_drop_target = False
        self.update()
        super().dragLeaveEvent(e)

    def dropEvent(self, e) -> None:
        self._is_drop_target = False
        self.update()
        source_id = bytes(
            e.mimeData().data("application/x-shortboy-launcher")
        ).decode("utf-8", errors="replace")
        target_id = self._data.get("id", "")
        if source_id and target_id and source_id != target_id:
            self.swap_requested.emit(source_id, target_id)
            e.acceptProposedAction()
            return
        e.ignore()

    # ── Context menu ──────────────────────────────────────────────────────────

    def contextMenuEvent(self, e) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(get_theme_manager().render_stylesheet(_MENU_QSS))
        act_edit   = menu.addAction("✏   Edit")
        act_refresh_icon = None
        if str(self._data.get("type", "")).casefold() == "url":
            act_refresh_icon = menu.addAction("↻   Refresh website icon")
        menu.addSeparator()
        act_delete = menu.addAction("🗑   Delete")
        act_delete.setObjectName("deleteAction")

        chosen = menu.exec(e.globalPos())
        if chosen is act_edit:
            self.edit_requested.emit(dict(self._data))
        elif act_refresh_icon is not None and chosen is act_refresh_icon:
            self.icon_refresh_requested.emit(dict(self._data))
        elif chosen is act_delete:
            self.delete_requested.emit(dict(self._data))

    # ── Paint ─────────────────────────────────────────────────────────────────

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        try:
            # ── Theme colours (read live — theme switches take effect instantly) ──
            tm      = get_theme_manager()
            bg_rest = tm.get_color("button-bg")
            bg_hvr  = tm.get_color("button-bg-hover")
            bg_prs  = tm.get_color("button-bg-press")
            bd_rest = tm.get_color("button-border")
            txt_r   = tm.get_color("button-text")
            txt_h   = tm.get_color("button-text-hover")
            radius  = float(tm.get_int("button-radius", 14))

            if self._is_dragging:
                p.setOpacity(0.32)

            t       = self._hover_t
            pressed = self.isDown()
            rect    = self.rect().adjusted(1, 1, -1, -1)
            w, h    = rect.width(), rect.height()
            rf      = QRectF(rect)

            # ── Card background ───────────────────────────────────────────────
            path = QPainterPath()
            path.addRoundedRect(rf, radius, radius)
            p.fillPath(path, _lerp(bg_rest, bg_prs if pressed else bg_hvr, t))

            # Drop-target accent wash
            if self._is_drop_target:
                tint = QColor(self._accent); tint.setAlpha(20)
                p.fillPath(path, tint)

            # Top-edge gradient glow on hover
            if t > 0.01 and not self._is_drop_target:
                grad = QLinearGradient(0, rect.top(), 0, rect.top() + h * 0.4)
                c0 = QColor(self._accent); c0.setAlpha(int(24 * t))
                c1 = QColor(self._accent); c1.setAlpha(0)
                grad.setColorAt(0, c0); grad.setColorAt(1, c1)
                p.fillPath(path, grad)

            # ── Border ────────────────────────────────────────────────────────
            if self._is_drop_target:
                glow = QColor(self._accent); glow.setAlpha(210)
                p.setPen(QPen(glow, 2.2))
            else:
                ab = QColor(self._accent); ab.setAlpha(int(175 * t))
                p.setPen(QPen(_lerp(bd_rest, ab, t), 1.5))
            p.drawPath(path)

            # ── Icon ──────────────────────────────────────────────────────────
            cfg     = get_config()
            label   = self._data.get("label", "")
            font    = QFont(tm.get_var("font-family", "Segoe UI"),
                            cfg.label_size, QFont.Medium)
            metrics = QFontMetrics(font)
            icon_d  = int(min(w, h) * cfg.icon_ratio)
            icon_d  = max(cfg.tile_abs_min // 2, min(icon_d, cfg.icon_max_px))
            label_visible = (
                self._show_label
                and bool(label)
                and h >= icon_d + 5 + metrics.height() + 16
            )
            text_h  = metrics.height() if label_visible else 0
            icon_y  = rect.top() + max(8, (h - icon_d - text_h) // 2)
            icon_x  = rect.left() + (w - icon_d) // 2
            icon_rf = QRectF(icon_x, icon_y, icon_d, icon_d)

            if self._pixmap:
                self._paint_pixmap(p, icon_rf)
            else:
                self._paint_letter(p, icon_rf, label, t)

            # ── Label ─────────────────────────────────────────────────────────
            if label_visible:
                p.setPen(_lerp(txt_r, txt_h, t))
                p.setFont(font)
                label_width = max(0, int(w - 16))
                lbl_rf = QRectF(
                    rect.left() + 8, icon_y + icon_d + 5, label_width, text_h
                )
                short_label = metrics.elidedText(
                    label, Qt.ElideRight, label_width
                )
                p.drawText(lbl_rf, Qt.AlignCenter, short_label)
        finally:
            p.end()

    # ── Icon helpers ──────────────────────────────────────────────────────────

    def _paint_letter(self, p: QPainter, rf: QRectF,
                      label: str, t: float) -> None:
        """Coloured circle with first-letter initial."""
        cbg = QColor(self._accent); cbg.setAlpha(int(36 + 28 * t))
        p.setPen(Qt.NoPen); p.setBrush(cbg)
        p.drawEllipse(rf)

        ring = QColor(self._accent); ring.setAlpha(int(75 + 60 * t))
        p.setPen(QPen(ring, 1.2)); p.setBrush(Qt.NoBrush)
        p.drawEllipse(rf.adjusted(.6, .6, -.6, -.6))

        cfg   = get_config()
        ch    = label[0].upper() if label else "?"
        fsize = max(cfg.label_size, int(rf.height() * 0.40))
        p.setFont(QFont("Segoe UI", fsize, QFont.DemiBold))
        lc = QColor(self._accent); lc.setAlpha(int(170 + 70 * t))
        p.setPen(lc)
        p.drawText(rf, Qt.AlignCenter, ch)

    def _paint_pixmap(self, p: QPainter, rf: QRectF) -> None:
        """Draw the original image directly at display resolution, clipped to a circle."""
        clip = QPainterPath(); clip.addEllipse(rf)
        p.save(); p.setClipPath(clip)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        source = QRectF(self._pixmap.rect())
        scale = min(rf.width() / source.width(), rf.height() / source.height())
        draw_width = source.width() * scale
        draw_height = source.height() * scale
        target = QRectF(
            rf.center().x() - draw_width / 2,
            rf.center().y() - draw_height / 2,
            draw_width,
            draw_height,
        )
        p.drawPixmap(target, self._pixmap, source)
        p.restore()

    # ── Misc helpers ──────────────────────────────────────────────────────────

    @staticmethod
    def _load_pixmap(icon: str) -> QPixmap | None:
        if not icon:
            return None
        px = QPixmap(str(Path(icon))) if Path(icon).exists() else None
        return px if (px and not px.isNull()) else None

    def _animate_to(self, target: float) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._hover_t)
        self._anim.setEndValue(target)
        self._anim.start()

    def _on_clicked(self) -> None:
        self.launch_requested.emit(dict(self._data))

    def sizeHint(self) -> QSize:
        cfg = get_config()
        return QSize(cfg.tile_pref_w, cfg.tile_pref_h)