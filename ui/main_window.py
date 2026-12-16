"""
ui/main_window.py
Main application window.

Owns:
- DatabaseManager (storage layer)
- GridWidget  (launcher grid)
- Toolbar     (Add, Settings shortcuts)
- Status bar  (feedback, category, launcher counts, grid and tile size)

All business logic is delegated to logic/ and storage/ modules.
"""
from __future__ import annotations

import logging
import sys

from PySide6.QtCore  import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui   import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QComboBox, QHBoxLayout, QLabel, QMainWindow,
    QPushButton, QScrollArea, QSizePolicy, QStatusBar, QSystemTrayIcon,
    QToolBar, QVBoxLayout, QWidget,
)

from dialogs.add_button_dialog import AddButtonDialog
from dialogs.existing_launcher_dialog import ExistingLauncherDialog
from dialogs.settings_dialog   import SettingsDialog
from logic.launcher            import launch as do_launch
from storage.config_manager    import ConfigManager
from storage.database_manager  import DatabaseError, DatabaseManager
from storage.favicon_manager   import download_favicon
from ui.error_dialog           import show_error_dialog
from ui.tray_icon              import TrayIcon
from app_support              import SettingsManager
from widgets.grid_widget       import GridWidget
from widgets.launcher_button   import LauncherButton

log = logging.getLogger(__name__)


class _FaviconSignals(QObject):
    completed = Signal(str, str, str)


class _FaviconFetch(QRunnable):
    def __init__(self, launcher_id: str, label: str, target: str) -> None:
        super().__init__()
        self.launcher_id = launcher_id
        self.label = label
        self.target = target
        self.signals = _FaviconSignals()

    def run(self) -> None:
        try:
            icon_path = download_favicon(self.target) or ""
            self.signals.completed.emit(self.launcher_id, icon_path, "")
        except Exception as exc:
            log.exception("Unexpected favicon download failure for %s", self.target)
            self.signals.completed.emit(self.launcher_id, "", str(exc))


# ── Win32 helper (module-level, Windows-only) ─────────────────────────────────

def _win32_bring_to_front(win_id) -> None:
    """
    Call Win32 SetForegroundWindow to bypass Windows' focus-stealing prevention.
    Qt's activateWindow() is sometimes silently ignored by the OS when the
    calling process is not already in the foreground; this ctypes call
    forces the issue.  Safe no-op on non-Windows or if ctypes is unavailable.
    """
    try:
        import ctypes
        hwnd = int(win_id)
        ctypes.windll.user32.ShowWindow(hwnd, 9)   # SW_RESTORE = 9
        ctypes.windll.user32.SetForegroundWindow(hwnd)
    except Exception:
        pass  # never let a Win32 helper crash the app


class MainWindow(QMainWindow):
    """
    Top-level window. Pass an explicit *storage* for testing; omit it to use
    the default on-disk SQLite database.
    """

    def __init__(self, storage: DatabaseManager | None = None) -> None:
        super().__init__()
        self._storage  = storage or DatabaseManager()
        self._settings = SettingsManager()           # OS-level (window geometry etc.)
        self._config   = ConfigManager(self._storage)
        self._settings_dlg: SettingsDialog | None = None
        self._theme_change_connected = False
        self._category_filter = "All"
        self._all_launchers: list[dict] = []
        self._storage_available = False
        self._favicon_tasks: dict[str, _FaviconFetch] = {}
        self._launcher_icon_refreshes: dict[str, _FaviconFetch] = {}
        self._edit_icon_refreshes: dict[
            str, tuple[_FaviconFetch, AddButtonDialog]
        ] = {}

        self._init_tile_size()
        self._init_theme()           # load saved theme before building UI

        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(self._clear_status)

        self._setup_window()
        self._build_toolbar()
        self._build_central()
        self._build_statusbar()
        self._apply_theme_styles()
        self._load_from_storage()
        self._setup_tray()

    # ── Tile size ─────────────────────────────────────────────────────────────

    def _init_tile_size(self) -> None:
        """Load the saved tile-size preset from the app configuration."""
        from app_support import TileSize, set_size
        saved = self._config.get("appearance.tile_size", TileSize.MEDIUM.value)
        try:
            size = TileSize(saved)
        except (TypeError, ValueError):
            size = TileSize.MEDIUM
        set_size(size)

    def _init_theme(self) -> None:
        """Load the saved theme from config and apply it to the app."""
        from app_support import get_theme_manager
        theme_id = self._config.get("appearance.theme", "dark")
        tm = get_theme_manager()
        available_ids = {theme["id"] for theme in tm.available_themes()}
        if not isinstance(theme_id, str) or theme_id not in available_ids:
            theme_id = "dark"
            self._config.set("appearance.theme", theme_id)
        tm.load_theme(theme_id, QApplication.instance())
        if not self._theme_change_connected:
            tm.theme_changed.connect(self._on_theme_changed)
            self._theme_change_connected = True

    def _on_theme_changed(self, theme_id: str) -> None:
        """Repaint all custom-painted tiles after a theme switch."""
        for tile in self._grid.all_tiles():
            tile.update()
        self._apply_theme_styles()
        self.set_status(f"Theme applied.", ttl=2_000)

    # ── Window ────────────────────────────────────────────────────────────────

    def _setup_window(self) -> None:
        self.setWindowTitle("ShortBoy")
        self._restore_geometry()   # must run after title is set

    # ── Toolbar ───────────────────────────────────────────────────────────────

    def _build_toolbar(self) -> None:
        tb = QToolBar("Main Toolbar", self)
        tb.setObjectName("mainToolbar")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(Qt.TopToolBarArea, tb)

        self._category_sidebar_action = QAction("☰  Categories", self)
        self._category_sidebar_action.setCheckable(True)
        self._category_sidebar_action.setToolTip("Show or hide launcher categories")
        self._category_sidebar_action.toggled.connect(
            self._on_toggle_category_sidebar
        )
        tb.addAction(self._category_sidebar_action)

        tb.addSeparator()

        act_add = QAction("＋  Add Button", self)
        act_add.setToolTip("Add a new launcher button  (Ctrl+N)")
        act_add.setShortcut(QKeySequence("Ctrl+N"))
        act_add.triggered.connect(self._on_open_add_dialog)
        tb.addAction(act_add)
        self._add_action = act_add

        tb.addSeparator()

        act_settings = QAction("⚙  Settings", self)
        act_settings.setToolTip("Open Settings  (Ctrl+,)")
        act_settings.setShortcut(QKeySequence("Ctrl+,"))
        act_settings.triggered.connect(self._on_open_settings)
        tb.addAction(act_settings)
        self._settings_action = act_settings

        self._retry_storage_action = QAction("↻  Retry Database", self)
        self._retry_storage_action.setToolTip("Retry connecting to the app database")
        self._retry_storage_action.setVisible(False)
        self._retry_storage_action.triggered.connect(self._retry_database)
        tb.addSeparator()
        tb.addAction(self._retry_storage_action)

    def _build_size_picker(self) -> QWidget:
        """Labelled combo box for selecting the tile-size preset."""
        from PySide6.QtWidgets import QComboBox, QHBoxLayout
        from app_support import TileSize, get_size, CONFIGS

        wrapper = QWidget()
        lay = QHBoxLayout(wrapper)
        lay.setContentsMargins(4, 0, 4, 0)
        lay.setSpacing(6)

        lbl = QLabel("Size")
        lbl.setStyleSheet("color: #50506A; font-size: 11px;")

        self._size_combo = QComboBox()
        self._size_combo.setFixedWidth(92)
        self._size_combo.setToolTip("Change launcher tile size")
        for size in TileSize:
            self._size_combo.addItem(CONFIGS[size].name, userData=size.value)
        self._size_combo.setCurrentText(CONFIGS[get_size()].name)
        self._size_combo.currentIndexChanged.connect(self._on_size_changed)

        lay.addWidget(lbl)
        lay.addWidget(self._size_combo)
        return wrapper

    def _on_size_changed(self, _index: int) -> None:
        """Apply the selected size preset and rebuild the grid instantly."""
        from app_support import TileSize, set_size, CONFIGS
        value = self._size_combo.currentData()
        try:
            size = TileSize(value)
        except (ValueError, TypeError):
            return
        set_size(size)
        self._config.set("appearance.tile_size", size.value)   # ← config, not settings
        if self._load_from_storage():
            self.set_status(f"Tile size: {CONFIGS[size].name}", ttl=2_500)

    # ── Settings dialog ───────────────────────────────────────────────────────

    def _on_open_settings(self) -> None:
        """Open (or focus) the non-modal Settings window."""
        if self._settings_dlg and self._settings_dlg.isVisible():
            self._settings_dlg.raise_()
            self._settings_dlg.activateWindow()
            return

        self._settings_dlg = SettingsDialog(config=self._config, parent=self)
        self._settings_dlg.settings_changed.connect(self._on_setting_changed)
        self._settings_dlg.show()

    def _on_setting_changed(self, key: str, value: object) -> None:
        """React to any settings_changed signal from the Settings dialog."""
        if key == "appearance.tile_size":
            from app_support import TileSize, set_size, CONFIGS
            try:
                size = TileSize(str(value))
            except ValueError:
                return
            set_size(size)
            if hasattr(self, "_size_combo"):
                self._size_combo.blockSignals(True)
                self._size_combo.setCurrentText(CONFIGS[size].name)
                self._size_combo.blockSignals(False)
            if self._load_from_storage():
                self.set_status(f"Tile size: {CONFIGS[size].name}", ttl=2_500)

        elif key == "appearance.theme":
            # Theme already applied by the settings dialog;
            # just repaint tiles and update status.
            for tile in self._grid.all_tiles():
                tile.update()

        elif key == "appearance.show_launcher_labels":
            if not isinstance(value, bool):
                log.error("Ignoring invalid launcher-label visibility setting.")
                return
            self._grid.set_launcher_labels_visible(value)

        elif key == "general.data_imported":
            self._init_tile_size()
            self._init_theme()
            if hasattr(self, "_size_combo"):
                from app_support import CONFIGS, get_size
                self._size_combo.blockSignals(True)
                self._size_combo.setCurrentText(CONFIGS[get_size()].name)
                self._size_combo.blockSignals(False)
            if self._load_from_storage():
                self.set_status("Data imported.")

        elif key == "general.categories":
            if (
                not isinstance(value, tuple)
                or len(value) != 2
                or not isinstance(value[0], list)
                or not isinstance(value[1], list)
                or not all(isinstance(name, str) for name in value[0])
                or not all(
                    isinstance(change, tuple)
                    and len(change) == 2
                    and all(isinstance(name, str) for name in change)
                    for change in value[1]
                )
            ):
                log.error("Ignoring malformed category settings update.")
                self.set_status("⚠  Invalid category update.", ttl=6_000)
                return
            categories, changes = value
            try:
                if changes and not self._storage.apply_category_changes(changes):
                    self.set_status(
                        "⚠  Failed to update launcher categories.", ttl=6_000
                    )
                    return
            except DatabaseError as exc:
                self._handle_database_error(exc)
                return

            for old_name, new_name in changes:
                if self._category_filter == old_name:
                    self._category_filter = new_name
            self._config.set_categories(categories)
            if self._load_from_storage():
                self.set_status("Categories updated.")

    # ── Central widget ────────────────────────────────────────────────────────

    def _build_central(self) -> None:
        central = QWidget(self)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._category_sidebar = QWidget()
        self._category_sidebar.setObjectName("categorySidebar")
        self._category_sidebar.setFixedWidth(190)
        sidebar_layout = QVBoxLayout(self._category_sidebar)
        sidebar_layout.setContentsMargins(12, 18, 12, 12)
        sidebar_layout.setSpacing(5)
        sidebar_title = QLabel("CATEGORIES")
        sidebar_title.setObjectName("categorySidebarTitle")
        sidebar_layout.addWidget(sidebar_title)
        sidebar_layout.addSpacing(8)

        category_scroll = QScrollArea()
        category_scroll.setWidgetResizable(True)
        category_scroll.setFrameShape(QScrollArea.NoFrame)
        category_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        category_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        category_container = QWidget()
        category_container.setStyleSheet("background: transparent;")
        self._category_buttons_layout = QVBoxLayout(category_container)
        self._category_buttons_layout.setSpacing(3)
        self._category_buttons_layout.addStretch()
        category_scroll.setWidget(category_container)
        sidebar_layout.addWidget(category_scroll, 1)

        self._category_sidebar.hide()
        layout.addWidget(self._category_sidebar)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._scroll.setFrameShape(QScrollArea.NoFrame)

        self._grid = GridWidget()

        # Wire all grid signals
        self._grid.launch_requested.connect(self._on_launch)
        self._grid.add_requested.connect(self._on_open_add_dialog)
        self._grid.add_existing_requested.connect(self._on_add_existing_requested)
        self._grid.edit_requested.connect(self._on_edit_requested)
        self._grid.delete_requested.connect(self._on_delete_requested)
        self._grid.icon_refresh_requested.connect(
            self._on_launcher_icon_refresh_requested
        )
        self._grid.order_changed.connect(self._on_order_changed)

        self._scroll.setWidget(self._grid)
        layout.addWidget(self._scroll, 1)
        self.setCentralWidget(central)

    def _apply_theme_styles(self) -> None:
        from app_support import get_theme_manager
        theme = get_theme_manager()
        canvas = theme.get_var("canvas-bg", "#0F0F13")
        sidebar = theme.get_var("toolbar-bg", "#16161F")
        border = theme.get_var("toolbar-border", "#1A1A2A")
        primary = theme.get_var("text-primary", "#E2E2F2")
        secondary = theme.get_var("text-secondary", "#9898B2")
        hover = theme.get_var("button-bg-hover", "#1F1F30")
        selected = theme.get_var("accent-dim", "#23264A")

        grid_background = (
            theme.get_var("canvas-background")
            if theme.current_theme_id == "liquid"
            else canvas
        )
        self._grid.setStyleSheet(
            f"GridWidget {{ background: {grid_background}; }}"
        )
        self._category_sidebar.setStyleSheet(f"""
            QWidget#categorySidebar {{
                background-color: {sidebar};
                border-right: 1px solid {border};
            }}
            QLabel#categorySidebarTitle {{
                color: {secondary};
                font-size: 10px;
                font-weight: 600;
                letter-spacing: 1px;
                background: transparent;
            }}
            QPushButton#categoryFilterButton {{
                background: transparent;
                color: {secondary};
                border: none;
                border-radius: 6px;
                text-align: left;
                padding: 8px 10px;
                font-size: 12px;
            }}
            QPushButton#categoryFilterButton:hover {{
                background: {hover};
                color: {primary};
            }}
            QPushButton#categoryFilterButton:checked {{
                background: {selected};
                color: {primary};
            }}
        """)
        self._status_label.setStyleSheet(
            f"color: {secondary}; padding-left: 8px;"
        )
        self._summary_info.setStyleSheet(
            f"color: {secondary}; font-size: 11px; padding: 0 0 0 8px;"
        )

    def _on_toggle_category_sidebar(self, visible: bool) -> None:
        self._category_sidebar.setVisible(visible)

    def _refresh_category_sidebar(self) -> None:
        """Rebuild sidebar filters from configured and launcher categories."""
        categories = self._config.get_categories()
        known = {name.casefold() for name in categories}
        for launcher in self._all_launchers:
            name = str(launcher.get("category") or "Uncategorized").strip()
            if name and name.casefold() not in known:
                categories.append(name)
                known.add(name.casefold())

        if categories != self._config.get_categories():
            self._config.set_categories(categories)

        if (
            self._category_filter != "All"
            and self._category_filter.casefold() not in known
        ):
            self._category_filter = "All"

        while self._category_buttons_layout.count():
            item = self._category_buttons_layout.takeAt(0)
            button = item.widget()
            if button is not None:
                button.deleteLater()

        for category in ["All", *categories]:
            button = QPushButton(category)
            button.setObjectName("categoryFilterButton")
            button.setCheckable(True)
            button.setChecked(
                category.casefold() == self._category_filter.casefold()
            )
            button.setToolTip(category)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(
                lambda checked=False, name=category: self._on_category_selected(name)
            )
            self._category_buttons_layout.addWidget(button)
        self._category_buttons_layout.addStretch()

    def _on_category_selected(self, category: str) -> None:
        self._category_filter = category
        self._load_from_storage()

    # ── Status bar ────────────────────────────────────────────────────────────

    def _build_statusbar(self) -> None:
        bar = QStatusBar(self)
        bar.setObjectName("statusBar")

        self._status_label = QLabel("Ready")
        self._status_label.setObjectName("statusMessage")
        bar.addWidget(self._status_label, 1)

        self._summary_info = QLabel()
        self._summary_info.setMaximumWidth(240)
        bar.addPermanentWidget(self._summary_info)

        self.setStatusBar(bar)

    def set_status(self, message: str, ttl: int = 5_000) -> None:
        """Show *message* in the status bar; auto-clear after *ttl* ms."""
        self._status_label.setText(message)
        self._status_timer.start(ttl)

    def _clear_status(self) -> None:
        self._status_label.setText("Ready")

    def _refresh_statusbar(self) -> None:
        visible = self._grid.button_count
        total = len(self._all_launchers)
        category = self._category_filter
        is_filtered = category.casefold() != "all"
        if is_filtered:
            self._summary_info.setText(f"{category} · {visible}/{total}")
            self._summary_info.setToolTip(
                f"Showing {visible} launchers in {category}; {total} total"
            )
            title = f"{visible} of {total} launchers"
        else:
            noun = "launcher" if total == 1 else "launchers"
            self._summary_info.setText(f"{total} {noun}")
            self._summary_info.setToolTip(f"{total} {noun} total")
            title = f"{total} {noun}"
        self.setWindowTitle(f"ShortBoy  —  {title}")

    # ── Storage → UI ──────────────────────────────────────────────────────────

    def _load_from_storage(self) -> bool:
        """Load database records, preserving the current UI if the read fails."""
        try:
            launchers = self._storage.load_launchers()
        except DatabaseError as exc:
            self._handle_database_error(exc)
            return False

        self._set_storage_available(True)
        self._all_launchers = launchers
        self._refresh_category_sidebar()
        launchers = self._all_launchers
        if self._category_filter != "All":
            launchers = [
                launcher for launcher in launchers
                if str(launcher.get("category", "Uncategorized")).casefold()
                == self._category_filter.casefold()
            ]
        self._grid.load_buttons(
            launchers,
            show_add_existing=self._category_filter.casefold() != "all",
        )
        show_labels = self._config.get("appearance.show_launcher_labels", True)
        if not isinstance(show_labels, bool):
            log.warning("Invalid launcher-label visibility setting; using default.")
            show_labels = True
        self._grid.set_launcher_labels_visible(show_labels)
        self._refresh_statusbar()

        n = len(launchers)
        if n:
            self.set_status(f"Loaded {n} launcher{'s' if n != 1 else ''}.", ttl=4_000)
        elif self._category_filter != "All":
            self.set_status(
                f"No launchers in {self._category_filter}.",
                ttl=4_000,
            )
        else:
            self.set_status(
                "No launchers yet — click  ＋ Add Button  or press Ctrl+N.",
                ttl=8_000,
            )
        return True

    def _handle_database_error(self, error: DatabaseError) -> None:
        log.error("Database operation failed: %s", error)
        self._set_storage_available(False)
        self.set_status(
            "⚠  Database unavailable — changes are disabled.",
            ttl=30_000,
        )
        show_error_dialog(
            parent=self.centralWidget(),
            title="Database error",
            detail=str(error),
        )

    def _set_storage_available(self, available: bool) -> None:
        self._storage_available = available
        self._category_sidebar_action.setEnabled(available)
        self._add_action.setEnabled(available)
        self._settings_action.setEnabled(available)
        self._grid.setEnabled(available)
        self._category_sidebar.setEnabled(available)
        if self._settings_dlg is not None:
            self._settings_dlg.setEnabled(available)
        self._retry_storage_action.setVisible(not available)

    def _retry_database(self) -> None:
        if self._load_from_storage():
            self.set_status("Database connection restored.")

    # ── Dialog: Add ───────────────────────────────────────────────────────────

    def _on_open_add_dialog(self) -> None:
        if not self._storage_available:
            return
        default_category = (
            self._category_filter
            if self._category_filter != "All"
            else "Uncategorized"
        )
        dlg = AddButtonDialog(
            parent=self,
            categories=self._config.get_categories(),
            default_category=default_category,
        )
        if dlg.exec() != AddButtonDialog.Accepted:
            self.set_status("Cancelled.", ttl=2_000)
            return

        data = dlg.result_data()
        fetch_favicon = data["type"] == "url" and not data.get("icon")

        entry = self._storage.add_launcher(data)
        if entry is None:
            self.set_status("⚠  Failed to save — check logs.", ttl=6_000)
            return

        if not self._load_from_storage():
            return
        if fetch_favicon:
            task = _FaviconFetch(entry["id"], entry["label"], entry["target"])
            task.setAutoDelete(False)
            task.signals.completed.connect(self._on_favicon_fetched)
            self._favicon_tasks[entry["id"]] = task
            QThreadPool.globalInstance().start(task)
            self.set_status(f"Added \u2018{entry['label']}\u2019 — fetching website icon…")
        else:
            self.set_status(f"Added \u2018{entry['label']}\u2019.")

    def _on_add_existing_requested(self) -> None:
        if not self._storage_available or self._category_filter.casefold() == "all":
            return

        candidates = [
            entry for entry in self._all_launchers
            if str(entry.get("category", "Uncategorized")).casefold()
            != self._category_filter.casefold()
        ]
        if not candidates:
            self.set_status("No other launchers are available to add.")
            return

        dlg = ExistingLauncherDialog(
            candidates,
            target_category=self._category_filter,
            parent=self,
        )
        if dlg.exec() != ExistingLauncherDialog.Accepted:
            return

        selected = dlg.selected_launchers()
        if not selected:
            return
        launcher_ids: list[str] = []
        for entry in selected:
            launcher_id = entry.get("id")
            if not isinstance(launcher_id, str) or not launcher_id:
                self.set_status(
                    "⚠  One or more launchers could not be identified.",
                    ttl=6_000,
                )
                return
            launcher_ids.append(launcher_id)
        if not self._storage.update_launcher_categories(
            launcher_ids, self._category_filter
        ):
            self.set_status("⚠  Could not move the selected launchers.", ttl=6_000)
            return
        if self._load_from_storage():
            if len(selected) == 1:
                message = f"Moved \u2018{selected[0]['label']}\u2019"
            else:
                message = f"Moved {len(selected)} launchers"
            self.set_status(f"{message} to {self._category_filter}.")

    def _on_favicon_fetched(
        self, launcher_id: str, icon_path: str, error: str
    ) -> None:
        task = self._favicon_tasks.pop(launcher_id, None)
        if not self._storage_available:
            return

        if error:
            log.error("Favicon download failed for launcher %s: %s", launcher_id, error)
            label = task.label if task is not None else "launcher"
            self.set_status(
                f"⚠  Could not fetch the website icon for ‘{label}’; "
                "using launcher initials.",
                ttl=6_000,
            )
            show_error_dialog(
                parent=self.centralWidget(),
                title="Website icon download failed",
                detail=f"Could not fetch an icon for ‘{label}’. Using launcher initials.",
            )
            return
        if not icon_path:
            label = task.label if task is not None else "launcher"
            self.set_status(
                f"⚠  No website icon found for ‘{label}’; "
                "using launcher initials.",
                ttl=6_000,
            )
            show_error_dialog(
                parent=self.centralWidget(),
                title="No website icon found",
                detail=f"‘{label}’ will use its initials instead.",
            )
            return

        launcher = next(
            (entry for entry in self._all_launchers if entry.get("id") == launcher_id),
            None,
        )
        if (
            launcher is None
            or launcher.get("icon")
            or task is None
            or launcher.get("target") != task.target
        ):
            return
        if not self._storage.update_launcher(launcher_id, {"icon": icon_path}):
            self.set_status("⚠  Could not save the website icon.", ttl=6_000)
            return
        if self._load_from_storage():
            label = task.label if task is not None else "Launcher"
            self.set_status(f"Website icon loaded for \u2018{label}\u2019.")

    def _on_edit_icon_refresh_requested(
        self,
        dialog: AddButtonDialog,
        launcher_id: str,
        target: str,
    ) -> None:
        if not self._storage_available:
            dialog.set_icon_refreshing(False)
            self.set_status(
                "⚠  Database unavailable; icon was not refreshed.",
                ttl=6_000,
            )
            return
        if launcher_id in self._edit_icon_refreshes:
            dialog.set_icon_refreshing(False)
            self.set_status("An icon refresh is already in progress.")
            return

        task = _FaviconFetch(launcher_id, "Launcher", target)
        task.setAutoDelete(False)
        task.signals.completed.connect(self._on_edit_icon_refresh_fetched)
        self._edit_icon_refreshes[launcher_id] = (task, dialog)
        QThreadPool.globalInstance().start(task)
        self.set_status("Fetching website icon…")

    def _on_edit_icon_refresh_fetched(
        self,
        launcher_id: str,
        icon_path: str,
        error: str,
    ) -> None:
        request = self._edit_icon_refreshes.pop(launcher_id, None)
        if request is None:
            return
        task, dialog = request
        if not dialog.isVisible():
            return
        if error:
            log.error("Icon refresh failed for launcher %s: %s", launcher_id, error)
            dialog.set_icon_refreshing(False)
            self.set_status(
                "⚠  Website icon refresh failed; try again.",
                ttl=6_000,
            )
            show_error_dialog(
                parent=dialog,
                title="Website icon refresh failed",
                detail="Could not fetch the icon. Please try again.",
            )
            return
        if not icon_path:
            dialog.set_icon_refreshing(False)
            self.set_status(
                "⚠  No usable website icon was found at this URL.",
                ttl=6_000,
            )
            show_error_dialog(
                parent=dialog,
                title="No website icon found",
                detail="This website does not provide a usable icon.",
            )
            return
        if not dialog.apply_refreshed_icon(task.target, icon_path):
            self.set_status(
                "The URL changed while refreshing. Refresh the icon again to match it.",
                ttl=6_000,
            )
            return
        self.set_status("Icon downloaded. Save changes to apply it.")

    def _on_launcher_icon_refresh_requested(self, data: dict) -> None:
        launcher_id = data.get("id")
        target = data.get("target")
        label = str(data.get("label") or "Launcher")
        if (
            not isinstance(launcher_id, str)
            or not launcher_id
            or not isinstance(target, str)
            or not target
            or str(data.get("type", "")).casefold() != "url"
        ):
            self.set_status("⚠  Icon refresh is only available for website launchers.")
            return
        if not self._storage_available:
            self.set_status(
                "⚠  Database unavailable; icon was not refreshed.",
                ttl=6_000,
            )
            show_error_dialog(
                parent=self.centralWidget(),
                title="Icon refresh unavailable",
                detail="The database is unavailable. The icon was not refreshed.",
            )
            return
        if launcher_id in self._launcher_icon_refreshes:
            self.set_status("An icon refresh is already in progress.")
            return

        task = _FaviconFetch(launcher_id, label, target)
        task.setAutoDelete(False)
        task.signals.completed.connect(self._on_launcher_icon_refresh_fetched)
        self._launcher_icon_refreshes[launcher_id] = task
        QThreadPool.globalInstance().start(task)
        self.set_status(f"Refreshing website icon for ‘{label}’…")

    def _on_launcher_icon_refresh_fetched(
        self,
        launcher_id: str,
        icon_path: str,
        error: str,
    ) -> None:
        task = self._launcher_icon_refreshes.pop(launcher_id, None)
        if task is None or not self._storage_available:
            return

        if error:
            log.error("Icon refresh failed for launcher %s: %s", launcher_id, error)
            self.set_status(
                f"⚠  Could not refresh the website icon for ‘{task.label}’.",
                ttl=6_000,
            )
            show_error_dialog(
                parent=self.centralWidget(),
                title="Website icon refresh failed",
                detail=f"Could not fetch an icon for ‘{task.label}’.",
            )
            return
        if not icon_path:
            self.set_status(
                f"⚠  No usable website icon was found for ‘{task.label}’.",
                ttl=6_000,
            )
            show_error_dialog(
                parent=self.centralWidget(),
                title="No website icon found",
                detail=f"The existing icon for ‘{task.label}’ was kept.",
            )
            return

        launcher = next(
            (entry for entry in self._all_launchers if entry.get("id") == launcher_id),
            None,
        )
        if (
            launcher is None
            or str(launcher.get("type", "")).casefold() != "url"
            or launcher.get("target") != task.target
        ):
            self.set_status(
                f"‘{task.label}’ changed while refreshing; its icon was not updated.",
                ttl=6_000,
            )
            return
        try:
            updated = self._storage.update_launcher(
                launcher_id,
                {"icon": icon_path},
            )
        except DatabaseError as exc:
            self._handle_database_error(exc)
            return
        if not updated:
            self.set_status("⚠  Could not save the refreshed website icon.", ttl=6_000)
            show_error_dialog(
                parent=self.centralWidget(),
                title="Could not save icon",
                detail=f"The refreshed icon for ‘{task.label}’ was not saved.",
            )
            return
        if self._load_from_storage():
            self.set_status(f"Website icon refreshed for ‘{task.label}’.")

    # ── Dialog: Edit ──────────────────────────────────────────────────────────

    def _on_edit_requested(self, data: dict) -> None:
        dlg = AddButtonDialog(
            parent=self,
            data=data,
            categories=self._config.get_categories(),
        )
        dlg.icon_refresh_requested.connect(self._on_edit_icon_refresh_requested)
        if dlg.exec() != AddButtonDialog.Accepted:
            self.set_status("Edit cancelled.", ttl=2_000)
            return

        updated     = dlg.result_data()
        launcher_id = updated.pop("id", None) or data.get("id")

        if not launcher_id:
            self.set_status("⚠  Cannot update — launcher has no id.", ttl=6_000)
            return

        if not self._storage.update_launcher(launcher_id, updated):
            self.set_status("⚠  Update failed — launcher not found.", ttl=6_000)
            return

        if self._load_from_storage():
            self.set_status(f"Updated \u2018{updated.get('label', '?')}\u2019.")

    # ── Dialog: Delete ────────────────────────────────────────────────────────

    def _on_delete_requested(self, data: dict) -> None:
        label       = data.get("label", "?")
        launcher_id = data.get("id", "")

        if not self._confirm_delete(label):
            self.set_status("Delete cancelled.", ttl=2_000)
            return

        if not self._storage.remove_launcher(launcher_id):
            self.set_status(f"⚠  Could not delete \u2018{label}\u2019.", ttl=6_000)
            return

        if self._load_from_storage():
            self.set_status(f"Deleted \u2018{label}\u2019.")

    def _confirm_delete(self, label: str) -> bool:
        """Inline styled confirmation dialog. Returns True if user confirms."""
        from PySide6.QtWidgets import (
            QDialog, QFrame, QHBoxLayout, QLabel,
            QPushButton, QVBoxLayout,
        )
        from app_support import get_theme_manager
        from dialogs.window_drag import enable_window_drag

        theme = get_theme_manager()
        canvas = theme.get_var(
            "canvas-background",
            theme.get_var("canvas-bg", "#12121A"),
        )
        surface = theme.get_var("card-bg", "#1A1A28")
        border = theme.get_var("button-border", "#2A2A40")
        primary = theme.get_var("text-primary", "#E0E0F0")
        secondary = theme.get_var("text-secondary", "#C0C0D8")
        muted = theme.get_var("text-muted", "#68688A")
        hover = theme.get_var("button-bg-hover", "#222238")

        dlg = QDialog(self)
        dlg.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        dlg.setFixedSize(340, 162)
        dlg.setStyleSheet(f"""
            QDialog {{
                background: {canvas};
                border: 1px solid {border};
                border-radius: 10px;
            }}
            QLabel {{ color: {secondary}; font-size: 12px; background: transparent; }}
            #ttl   {{ font-size: 13px; font-weight: 600; color: {primary}; }}
            QPushButton {{
                border-radius: 7px; padding: 6px 20px;
                font-size: 12px; font-weight: 500;
            }}
            #keep {{
                background: {surface}; color: {muted};
                border: 1px solid {border};
            }}
            #keep:hover {{ background: {hover}; color: {secondary}; }}
            #del  {{
                background: #5C1818; color: #F0A0A0;
                border: 1px solid #9A2828;
            }}
            #del:hover  {{ background: #782020; color: #FFB8B8; }}
        """)

        root = QVBoxLayout(dlg)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)

        ttl = QLabel("Delete launcher?")
        ttl.setObjectName("ttl")
        title_bar = QFrame()
        title_layout = QHBoxLayout(title_bar)
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.addWidget(ttl)
        title_layout.addStretch()
        self._delete_dialog_drag = enable_window_drag(dlg, title_bar)

        body = QLabel(
            f"<b>{label}</b> will be permanently removed.<br>"
            "This action cannot be undone."
        )
        body.setWordWrap(True)

        row = QHBoxLayout()
        row.setSpacing(10)
        keep = QPushButton("Keep it");     keep.setObjectName("keep")
        dele = QPushButton("Yes, Delete"); dele.setObjectName("del")
        keep.setCursor(Qt.PointingHandCursor)
        dele.setCursor(Qt.PointingHandCursor)
        keep.clicked.connect(dlg.reject)
        dele.clicked.connect(dlg.accept)
        row.addStretch()
        row.addWidget(keep)
        row.addWidget(dele)

        root.addWidget(title_bar)
        root.addWidget(body)
        root.addLayout(row)

        return dlg.exec() == QDialog.Accepted

    # ── Launch ────────────────────────────────────────────────────────────────

    def _on_launch(self, data: dict) -> None:
        result = do_launch(data)
        if result.success:
            self.set_status(f"▶  {result.message}")
        else:
            self.set_status(f"⚠  {result.message}", ttl=6_000)
            show_error_dialog(
                parent=self.centralWidget(),
                title=result.message,
                detail=result.detail,
            )

    # ── Reorder ───────────────────────────────────────────────────────────────

    def _on_order_changed(self, ordered_ids: list) -> None:
        """Silently persist new button order — no grid rebuild needed."""
        if not self._storage_available:
            return
        try:
            if self._storage.reorder(ordered_ids):
                self.set_status("Order saved.", ttl=2_000)
            else:
                self.set_status("⚠  Could not save launcher order.", ttl=6_000)
        except DatabaseError as exc:
            self._handle_database_error(exc)

    # ── Tray ──────────────────────────────────────────────────────────────────

    def _setup_tray(self) -> None:
        """Create the system-tray icon and connect its signals."""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return

        self._tray = TrayIcon(parent=self)
        self._tray.show_requested.connect(self._on_tray_show)
        self._tray.quit_requested.connect(self._on_tray_quit)

    def _on_tray_show(self) -> None:
        """
        Reliably restore and focus the window regardless of current state.

        Handles all three cases:
          - Hidden (closed to tray)          → show() first
          - Minimised (taskbar)              → clear WindowMinimized flag
          - Visible but behind other windows → raise + activate is enough

        On Windows, also calls SetForegroundWindow via ctypes to bypass
        the OS focus-stealing prevention that can block activateWindow().
        """
        # ── 1. Ensure visible ─────────────────────────────────────────────────
        if not self.isVisible():
            self.show()

        # ── 2. Restore from minimised, preserving maximised state ─────────────
        state = self.windowState()
        if state & Qt.WindowMinimized:
            # Clear only the minimised bit; keep maximised/fullscreen if set
            self.setWindowState(state & ~Qt.WindowMinimized)

        # ── 3. Qt-level focus request ─────────────────────────────────────────
        self.raise_()
        self.activateWindow()

        # ── 4. Win32: force foreground (bypasses focus-stealing prevention) ────
        if sys.platform == "win32":
            _win32_bring_to_front(self.winId())

    def _on_tray_quit(self) -> None:
        if getattr(self, "_quitting", False):
            return
        self._quitting = True
        log.info("ShortBoy: shutdown requested")
        self._save_geometry()   # persist before exit
        if hasattr(self, "_tray") and self._tray is not None:
            try:
                self._tray.hide_and_cleanup()
            except Exception as exc:
                log.warning("Tray cleanup error: %s", exc)
        from PySide6.QtWidgets import QApplication
        QApplication.quit()

    # ── Window geometry persistence ───────────────────────────────────────────

    def _save_geometry(self) -> None:
        """Save window size and position to QSettings."""
        from PySide6.QtCore import QSettings
        qs = QSettings("ShortBoyApp", "ShortBoy")
        qs.setValue("window/geometry", self.saveGeometry())
        qs.sync()

    def _restore_geometry(self) -> None:
        """Restore window size and position from QSettings, if saved."""
        from PySide6.QtCore import QSettings
        qs  = QSettings("ShortBoyApp", "ShortBoy")
        geo = qs.value("window/geometry")
        if geo:
            self.restoreGeometry(geo)

    # ── Close → hide to tray ─────────────────────────────────────────────────

    def closeEvent(self, event: QCloseEvent) -> None:
        """
        Intercept the window-close request and hide to tray instead.
        The app can only fully exit via the tray menu → Exit.
        """
        tray_alive = (
            hasattr(self, "_tray")
            and self._tray is not None
            and self._tray.isVisible()
        )

        if tray_alive:
            event.ignore()          # do NOT close the window
            self._hide_to_tray()
        else:
            # No tray available (rare) — allow normal close
            event.accept()

    def _hide_to_tray(self) -> None:
        """Hide the window and, on the very first time, show a tray hint."""
        self._save_geometry()   # persist size before hiding
        self.hide()

        first_time = not self._settings.get_bool("ui/tray_hint_shown")
        if first_time:
            self._settings.set("ui/tray_hint_shown", True)
            # Small delay so the window finishes hiding before the balloon appears
            QTimer.singleShot(400, self._show_tray_hint)

    def _show_tray_hint(self) -> None:
        """One-time native balloon notification explaining hide-to-tray."""
        if not hasattr(self, "_tray"):
            return
        self._tray.notify(
            "ShortBoy is still running",
            "The app lives in your system tray.\n"
            "Double-click the icon to reopen it, or right-click to Exit.",
            duration_ms=6_000,
        )
