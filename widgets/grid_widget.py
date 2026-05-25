"""
widgets/grid_widget.py
Dynamic launcher grid — flow layout, no placeholders, size-aware.
Column count and spacing are read from the active TileConfig at runtime.
"""
from __future__ import annotations
import logging
from typing import Any

from PySide6.QtCore    import Qt, QSize, Signal
from PySide6.QtWidgets import QGridLayout, QSizePolicy, QSpacerItem, QWidget

from utils.tile_size     import get_config
from widgets.add_button_tile import AddButtonTile
from widgets.launcher_button import LauncherButton

log = logging.getLogger(__name__)


class GridWidget(QWidget):
    """
    Launcher grid with dynamic column count and size-aware layout.
    Reads spacing/margin/tile dimensions from utils.tile_size.get_config()
    so changing the preset instantly affects the next load_buttons() call.
    """

    launch_requested: Signal = Signal(dict)
    add_requested   : Signal = Signal()
    edit_requested  : Signal = Signal(dict)
    delete_requested: Signal = Signal(dict)
    order_changed   : Signal = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("GridWidget")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAttribute(Qt.WA_StyledBackground, True)

        self._buttons  : list[LauncherButton] = []
        self._add_tile : AddButtonTile | None = None
        self._last_cols: int = 0

        self._layout = QGridLayout(self)
        cfg = get_config()
        self._layout.setContentsMargins(cfg.margin, cfg.margin, cfg.margin, cfg.margin)
        self._layout.setSpacing(cfg.spacing)

        self._rebuild_widgets([])
        self._relayout()

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def button_count(self) -> int:
        return len(self._buttons)

    @property
    def cols(self) -> int:
        return self._last_cols

    @property
    def rows(self) -> int:
        n    = len(self._buttons) + 1
        cols = max(1, self._last_cols)
        return max(1, (n + cols - 1) // cols)

    def load_buttons(self, launchers: list[dict[str, Any]]) -> None:
        """Rebuild from launcher list using the current TileConfig."""
        self._rebuild_widgets(launchers)
        self._relayout()

    def tile_at(self, row: int, col: int) -> QWidget | None:
        item = self._layout.itemAtPosition(row, col)
        return item.widget() if (item and item.widget()) else None

    def all_tiles(self) -> list[QWidget]:
        result: list[QWidget] = list(self._buttons)
        if self._add_tile:
            result.append(self._add_tile)
        return result

    # ── Widget lifecycle ──────────────────────────────────────────────────────

    def _rebuild_widgets(self, launchers: list[dict[str, Any]]) -> None:
        """Delete old tiles, create fresh ones. Called on data change or size change."""
        self._clear_layout_items()

        for btn in self._buttons:
            btn.deleteLater()
        self._buttons.clear()

        if self._add_tile is not None:
            self._add_tile.deleteLater()
            self._add_tile = None

        ordered = sorted(launchers, key=lambda e: e.get("position", 0))
        for data in ordered:
            btn = LauncherButton(data, parent=self)
            btn.launch_requested.connect(self.launch_requested)
            btn.edit_requested.connect(self.edit_requested)
            btn.delete_requested.connect(self.delete_requested)
            btn.swap_requested.connect(self._on_swap_requested)
            self._buttons.append(btn)

        self._add_tile = AddButtonTile(parent=self)
        self._add_tile.add_requested.connect(self.add_requested)

    # ── Layout engine ─────────────────────────────────────────────────────────

    def _relayout(self) -> None:
        """
        Reposition all tiles. Reads margin/spacing from current TileConfig
        so layout adapts when the size preset changes.
        """
        cfg = get_config()

        # Update layout margins and spacing from current config
        self._layout.setContentsMargins(cfg.margin, cfg.margin, cfg.margin, cfg.margin)
        self._layout.setSpacing(cfg.spacing)

        self._clear_layout_items()

        cols = self._compute_cols()
        self._last_cols = cols

        all_items: list[QWidget] = list(self._buttons)
        if self._add_tile:
            all_items.append(self._add_tile)

        n      = len(all_items)
        n_rows = max(1, (n + cols - 1) // cols)

        for idx, widget in enumerate(all_items):
            r, c = divmod(idx, cols)
            self._layout.addWidget(widget, r, c)
            widget.show()

        for c in range(cols):
            self._layout.setColumnStretch(c, 1)

        # Bottom spacer keeps tile rows at their preferred height
        self._layout.addItem(
            QSpacerItem(0, 0, QSizePolicy.Minimum, QSizePolicy.Expanding),
            n_rows, 0, 1, cols,
        )
        self._layout.setRowStretch(n_rows, 1)

        self.updateGeometry()
        log.debug("GridWidget._relayout: %d buttons, %d cols, size=%s",
                  len(self._buttons), cols, cfg.name)

    def _compute_cols(self) -> int:
        """Derive optimal column count from available width and current TileConfig."""
        cfg       = get_config()
        available = self.width() - cfg.margin * 2
        if available <= 0:
            available = max(cfg.tile_min_w, 650)

        cols    = max(1, (available + cfg.spacing) // (cfg.tile_min_w + cfg.spacing))
        n_items = len(self._buttons) + 1
        return min(cols, max(1, n_items))

    def _clear_layout_items(self) -> None:
        while self._layout.count():
            self._layout.takeAt(0)
        for c in range(self._layout.columnCount()):
            self._layout.setColumnStretch(c, 0)
        for r in range(self._layout.rowCount()):
            self._layout.setRowStretch(r, 0)

    # ── Resize ────────────────────────────────────────────────────────────────

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._compute_cols() != self._last_cols:
            self._relayout()

    # ── Drag-and-drop swap ────────────────────────────────────────────────────

    def _on_swap_requested(self, source_id: str, target_id: str) -> None:
        src = self._find_button_by_id(source_id)
        tgt = self._find_button_by_id(target_id)
        if src is None or tgt is None:
            return
        src_data, tgt_data = src.data(), tgt.data()
        src.set_data({**tgt_data})
        tgt.set_data({**src_data})
        self.order_changed.emit(self._current_id_order())

    def _find_button_by_id(self, launcher_id: str) -> LauncherButton | None:
        return next(
            (b for b in self._buttons if b.data().get("id") == launcher_id),
            None,
        )

    def _current_id_order(self) -> list[str]:
        return [b.data()["id"] for b in self._buttons if b.data().get("id")]

    # ── Size hint ─────────────────────────────────────────────────────────────

    def sizeHint(self) -> QSize:
        cfg     = get_config()
        n_items = len(self._buttons) + 1
        cols    = max(1, self._last_cols or n_items)
        n_rows  = max(1, (n_items + cols - 1) // cols)
        w = cfg.margin * 2 + cols   * cfg.tile_pref_w + (cols   - 1) * cfg.spacing
        h = cfg.margin * 2 + n_rows * cfg.tile_pref_h + (n_rows - 1) * cfg.spacing
        return QSize(w, h)