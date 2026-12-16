"""
dialogs/settings_dialog.py

Non-modal settings window with a sidebar navigation and content panels.

Emits settings_changed(key, value) whenever a setting is saved so the
main window can react immediately without knowing dialog internals.

Panel registry
--------------
Each panel is a dict:
  {"id": str, "label": str, "icon": str, "widget_factory": callable}
Adding a new settings section = adding one entry to _PANELS and implementing
the factory.  The sidebar and stack are built automatically.
"""
from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore  import Qt, Signal
from PySide6.QtGui   import QColor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel,
    QPushButton, QSizePolicy, QStackedWidget,
    QVBoxLayout, QWidget,
)

from dialogs.category_dialog import CategoryDialog
from storage.config_manager  import ConfigManager
from app_support              import get_theme_manager
from widgets.segmented_control import SegmentedControl

# ── Dialog stylesheet ─────────────────────────────────────────────────────────
_QSS = """
QDialog#SettingsDialog {
    background: {{canvas-background}};
    border: 1px solid {{button-border}};
    border-radius: 12px;
}

/* ── Sidebar ── */
#sidebar {
    background-color: {{toolbar-bg}};
    border-right: 1px solid {{toolbar-border}};
    border-top-left-radius: 12px;
    border-bottom-left-radius: 12px;
}
#sidebarTitle {
    font-size: 11px;
    font-weight: 600;
    color: {{text-muted}};
    letter-spacing: 0.8px;
    padding: 0 4px;
    background: transparent;
}
#navBtn {
    background-color: transparent;
    color: {{text-secondary}};
    border: none;
    border-radius: 7px;
    text-align: left;
    padding: 8px 12px;
    font-size: 12px;
    font-weight: 500;
}
#navBtn:hover          { background-color: {{button-bg-hover}}; color: {{text-primary}}; }
#navBtn[active="true"] { background-color: {{accent-dim}}; color: {{accent}}; }

/* ── Content ── */
#contentArea { background-color: transparent; }
#panelTitle  { font-size: 15px; font-weight: 600; color: {{text-primary}}; background: transparent; }

/* ── Setting row ── */
#settingLabel { font-size: 12px; font-weight: 600; color: {{text-secondary}}; background: transparent; }
#settingDesc  { font-size: 11px; color: {{text-muted}}; background: transparent; }

/* ── Divider ── */
#divider {
    background-color: {{toolbar-border}};
    min-height: 1px; max-height: 1px;
}

/* ── Placeholder card ── */
#placeholderCard {
    background-color: {{toolbar-bg}};
    border: 1px dashed {{button-border}};
    border-radius: 8px;
}
#placeholderText { font-size: 11px; color: {{text-muted}}; font-style: italic; }

/* ── Close button ── */
#closeBtn {
    background: transparent;
    color: {{text-muted}};
    border: none;
    font-size: 16px;
    border-radius: 6px;
    padding: 0 4px;
}
#closeBtn:hover { color: {{text-primary}}; background: {{button-bg-hover}}; }
#manageCategoriesBtn {
    background-color: {{button-bg}};
    color: {{text-secondary}};
    border: 1px solid {{button-border}};
    border-radius: 7px;
    padding: 8px 14px;
    text-align: left;
}
#manageCategoriesBtn:hover { background-color: {{button-bg-hover}}; color: {{text-primary}}; }
#categorySummaryCard {
    background-color: {{toolbar-bg}};
    border: 1px solid {{button-border}};
    border-radius: 8px;
}
#categorySummaryCount {
    color: {{text-secondary}};
    font-size: 11px;
    font-weight: 600;
    background: transparent;
}
#categorySummaryNames {
    color: {{text-muted}};
    font-size: 11px;
    background: transparent;
}
"""


# ── Panel registry ────────────────────────────────────────────────────────────

def _panels() -> list[dict[str, Any]]:
    """
    Master list of settings panels.
    Add new panels here — the sidebar and stacked widget are built automatically.
    """
    return [
        {
            "id"            : "appearance",
            "label"         : "Appearance",
            "icon"          : "🎨",
            "widget_factory": _build_appearance_panel,
        },
        {
            "id"            : "general",
            "label"         : "General",
            "icon"          : "⚙",
            "widget_factory": _build_general_panel,
        },
    ]


# ─────────────────────────────────────────────────────────────────────────────

class SettingsDialog(QDialog):
    """
    Non-modal settings window.

    Signals
    -------
    settings_changed(key, value) — emitted when any setting is saved.
                                   key uses dot notation: "appearance.tile_size"
    """

    settings_changed: Signal = Signal(str, object)

    def __init__(
        self,
        config : ConfigManager,
        parent : QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._nav_buttons: list[QPushButton] = []

        self.setObjectName("SettingsDialog")
        self.setWindowTitle("Settings")
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setFixedSize(600, 440)
        self._theme_manager = get_theme_manager()
        self._theme_manager.theme_changed.connect(self._apply_theme)
        self._apply_theme()

        self._build_ui()
        self._select_panel(0)

        QShortcut(QKeySequence("Escape"), self, activated=self.close)

    def _apply_theme(self, _theme_id: str = "") -> None:
        self.setStyleSheet(self._theme_manager.render_stylesheet(_QSS))

    # ── UI construction ───────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        panels = _panels()

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_sidebar(panels))
        root.addWidget(self._build_content(panels), 1)

    def _build_sidebar(self, panels: list[dict]) -> QWidget:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(158)

        lay = QVBoxLayout(sidebar)
        lay.setContentsMargins(10, 18, 10, 18)
        lay.setSpacing(2)

        hdr = QLabel("SETTINGS")
        hdr.setObjectName("sidebarTitle")
        lay.addWidget(hdr)
        lay.addSpacing(10)

        for i, panel in enumerate(panels):
            btn = QPushButton(f"  {panel['icon']}  {panel['label']}")
            btn.setObjectName("navBtn")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _, idx=i: self._select_panel(idx))
            lay.addWidget(btn)
            self._nav_buttons.append(btn)

        lay.addStretch()
        return sidebar

    def _build_content(self, panels: list[dict]) -> QWidget:
        wrapper = QWidget()
        wrapper.setObjectName("contentArea")
        outer = QVBoxLayout(wrapper)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Header bar (panel title + close button)
        self._header_label = QLabel("")
        self._header_label.setObjectName("panelTitle")

        close_btn = QPushButton("✕")
        close_btn.setObjectName("closeBtn")
        close_btn.setFixedSize(28, 28)
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.clicked.connect(self.close)

        hdr_row = QHBoxLayout()
        hdr_row.setContentsMargins(28, 20, 20, 16)
        hdr_row.addWidget(self._header_label, 1)
        hdr_row.addWidget(close_btn)
        outer.addLayout(hdr_row)

        # Divider
        div = QFrame(); div.setObjectName("divider")
        outer.addWidget(div)

        # Stacked panels
        self._stack = QStackedWidget()
        for panel in panels:
            widget = panel["widget_factory"](self._config, self)
            self._stack.addWidget(widget)

        outer.addWidget(self._stack, 1)
        return wrapper

    # ── Navigation ────────────────────────────────────────────────────────────

    def _select_panel(self, index: int) -> None:
        panels = _panels()
        self._stack.setCurrentIndex(index)
        self._header_label.setText(panels[index]["label"])

        for i, btn in enumerate(self._nav_buttons):
            active = str(i == index).lower()
            btn.setProperty("active", active)
            btn.style().unpolish(btn)
            btn.style().polish(btn)


# ── Panel factory functions ───────────────────────────────────────────────────

def _build_appearance_panel(config: ConfigManager,
                             dialog: SettingsDialog) -> QWidget:
    """Appearance settings — tile size, theme + future style options."""
    panel = QWidget()
    lay   = QVBoxLayout(panel)
    lay.setContentsMargins(28, 24, 28, 24)
    lay.setSpacing(0)

    # ── Theme ─────────────────────────────────────────────────────────────────
    from PySide6.QtWidgets import QComboBox
    from app_support import get_theme_manager
    lay.addWidget(_setting_label("Theme"))
    lay.addSpacing(4)
    lay.addWidget(_setting_desc("Visual style for the launcher interface."))
    lay.addSpacing(10)

    tm     = get_theme_manager()
    themes = tm.available_themes()
    theme_combo = QComboBox()
    for t in themes:
        theme_combo.addItem(t["name"], userData=t["id"])
    current_theme = config.get("appearance.theme", "dark")
    available_theme_ids = {t["id"] for t in themes}
    if current_theme not in available_theme_ids:
        current_theme = "dark"
        config.set("appearance.theme", current_theme)
    for i in range(theme_combo.count()):
        if theme_combo.itemData(i) == current_theme:
            theme_combo.setCurrentIndex(i)
            break

    def _on_theme(index: int) -> None:
        theme_id = theme_combo.itemData(index)
        config.set("appearance.theme", theme_id)
        from PySide6.QtWidgets import QApplication
        tm.load_theme(theme_id, QApplication.instance())
        dialog.settings_changed.emit("appearance.theme", theme_id)

    theme_combo.currentIndexChanged.connect(_on_theme)
    lay.addWidget(theme_combo)

    lay.addSpacing(24)
    lay.addWidget(_divider())
    lay.addSpacing(20)

    # ── Tile size ─────────────────────────────────────────────────────────────
    lay.addWidget(_setting_label("Button Size"))
    lay.addSpacing(4)
    lay.addWidget(_setting_desc(
        "Controls how large launcher tiles appear in the grid."
    ))
    lay.addSpacing(12)

    from app_support import TileSize, CONFIGS
    options   = [(CONFIGS[s].name, s.value) for s in TileSize]
    size_ctrl = SegmentedControl(options)
    current   = config.get("appearance.tile_size", TileSize.MEDIUM.value)
    size_ctrl.set_value(current)

    def _on_size(value: str) -> None:
        config.set("appearance.tile_size", value)
        dialog.settings_changed.emit("appearance.tile_size", value)

    size_ctrl.value_changed.connect(_on_size)
    lay.addWidget(size_ctrl)

    lay.addStretch()
    return panel


def _build_general_panel(config: ConfigManager,
                          dialog: SettingsDialog) -> QWidget:
    """General preferences, including launcher category management."""
    panel = QWidget()
    lay   = QVBoxLayout(panel)
    lay.setContentsMargins(28, 24, 28, 24)
    lay.setSpacing(0)

    lay.addWidget(_setting_label("Categories"))
    lay.addSpacing(4)
    lay.addWidget(_setting_desc(
        "Create, rename, or remove categories used to organize launcher tiles."
    ))
    lay.addSpacing(16)

    summary = QFrame()
    summary.setObjectName("categorySummaryCard")
    summary_layout = QVBoxLayout(summary)
    summary_layout.setContentsMargins(14, 12, 14, 12)
    summary_layout.setSpacing(6)
    current_categories = config.get_categories()
    count_text = "category" if len(current_categories) == 1 else "categories"
    summary_count = QLabel(f"{len(current_categories)} {count_text}")
    summary_count.setObjectName("categorySummaryCount")
    summary_names = QLabel("  ·  ".join(current_categories))
    summary_names.setObjectName("categorySummaryNames")
    summary_names.setWordWrap(True)
    summary_layout.addWidget(summary_count)
    summary_layout.addWidget(summary_names)
    lay.addWidget(summary)
    lay.addSpacing(12)

    manage = QPushButton("Manage Categories…")
    manage.setObjectName("manageCategoriesBtn")
    manage.setCursor(Qt.PointingHandCursor)

    def _manage_categories() -> None:
        category_dialog = CategoryDialog(config.get_categories(), parent=dialog)
        if category_dialog.exec() == CategoryDialog.Accepted:
            categories, changes = category_dialog.result_data()
            dialog.settings_changed.emit(
                "general.categories", (categories, changes)
            )
            updated_categories = config.get_categories()
            count_text = "category" if len(updated_categories) == 1 else "categories"
            summary_count.setText(f"{len(updated_categories)} {count_text}")
            summary_names.setText("  ·  ".join(updated_categories))

    manage.clicked.connect(_manage_categories)
    lay.addWidget(manage)

    lay.addStretch()
    return panel


# ── Reusable row-building helpers ─────────────────────────────────────────────

def _setting_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("settingLabel")
    return lbl


def _setting_desc(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("settingDesc")
    lbl.setWordWrap(True)
    return lbl


def _divider() -> QFrame:
    d = QFrame()
    d.setObjectName("divider")
    return d


def _placeholder_card(message: str) -> QFrame:
    card = QFrame()
    card.setObjectName("placeholderCard")
    card.setMinimumHeight(60)
    inner = QVBoxLayout(card)
    inner.setAlignment(Qt.AlignCenter)
    lbl = QLabel(message)
    lbl.setObjectName("placeholderText")
    lbl.setAlignment(Qt.AlignCenter)
    inner.addWidget(lbl)
    return card