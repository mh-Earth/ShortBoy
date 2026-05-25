"""
ui/main_window.py
Main application window.

Owns:
- JsonManager (storage layer)
- GridWidget  (launcher grid)
- Toolbar     (Add, Settings shortcuts)
- Status bar  (feedback + grid info)

All business logic is delegated to logic/ and storage/ modules.
"""
from __future__ import annotations

import logging
import sys

from PySide6.QtCore  import Qt, QTimer
from PySide6.QtGui   import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QLabel, QMainWindow, QScrollArea,
    QSizePolicy, QStatusBar, QSystemTrayIcon,
    QToolBar, QWidget,
)

from dialogs.add_button_dialog import AddButtonDialog
from dialogs.settings_dialog   import SettingsDialog
from logic.launcher            import launch as do_launch
from storage.config_manager    import ConfigManager
from storage.json_manager      import JsonManager
from storage.recent_manager    import RecentManager
from ui.error_toast            import ErrorToast
from ui.tray_icon              import TrayIcon
from utils.settings_manager   import SettingsManager
from widgets.grid_widget       import GridWidget
from widgets.launcher_button   import LauncherButton

log = logging.getLogger(__name__)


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
    Top-level window.  Pass an explicit *storage* for testing;
    omit it to use the default on-disk JSON file.
    """

    def __init__(self, storage: JsonManager | None = None) -> None:
        super().__init__()
        self._storage  = storage or JsonManager()
        self._recents  = RecentManager()
        self._settings = SettingsManager()           # OS-level (window geometry etc.)
        self._config   = ConfigManager()             # JSON app config (tile size, theme…)
        self._settings_dlg: SettingsDialog | None = None

        self._init_tile_size()
        self._init_theme()           # load saved theme before building UI

        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(self._clear_status)

        self._setup_window()
        self._build_toolbar()
        self._build_central()
        self._build_statusbar()
        self._load_from_storage()
        self._setup_tray()

    # ── Tile size ─────────────────────────────────────────────────────────────

    def _init_tile_size(self) -> None:
        """Load the saved tile-size preset from JSON config and activate it."""
        from utils.tile_size import TileSize, set_size
        saved = self._config.get("appearance.tile_size", TileSize.MEDIUM.value)
        try:
            size = TileSize(saved)
        except ValueError:
            size = TileSize.MEDIUM
        set_size(size)

    def _init_theme(self) -> None:
        """Load the saved theme from config and apply it to the app."""
        from utils.theme_manager import get_theme_manager
        theme_id = self._config.get("appearance.theme", "dark")
        tm = get_theme_manager()
        tm.load_theme(theme_id, QApplication.instance())
        tm.theme_changed.connect(self._on_theme_changed)

    def _on_theme_changed(self, theme_id: str) -> None:
        """Repaint all custom-painted tiles after a theme switch."""
        for tile in self._grid.all_tiles():
            tile.update()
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

        act_add = QAction("＋  Add Button", self)
        act_add.setToolTip("Add a new launcher button  (Ctrl+N)")
        act_add.setShortcut(QKeySequence("Ctrl+N"))
        act_add.triggered.connect(self._on_open_add_dialog)
        tb.addAction(act_add)

        tb.addSeparator()

        act_settings = QAction("⚙  Settings", self)
        act_settings.setToolTip("Open Settings  (Ctrl+,)")
        act_settings.setShortcut(QKeySequence("Ctrl+,"))
        act_settings.triggered.connect(self._on_open_settings)
        tb.addAction(act_settings)

    def _build_size_picker(self) -> QWidget:
        """Labelled combo box for selecting the tile-size preset."""
        from PySide6.QtWidgets import QComboBox, QHBoxLayout
        from utils.tile_size import TileSize, get_size, CONFIGS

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
        from utils.tile_size import TileSize, set_size, CONFIGS
        value = self._size_combo.currentData()
        try:
            size = TileSize(value)
        except (ValueError, TypeError):
            return
        set_size(size)
        self._config.set("appearance.tile_size", size.value)   # ← config, not settings
        self._load_from_storage()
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
            from utils.tile_size import TileSize, set_size, CONFIGS
            try:
                size = TileSize(str(value))
            except ValueError:
                return
            set_size(size)
            if hasattr(self, "_size_combo"):
                self._size_combo.blockSignals(True)
                self._size_combo.setCurrentText(CONFIGS[size].name)
                self._size_combo.blockSignals(False)
            self._load_from_storage()
            self.set_status(f"Tile size: {CONFIGS[size].name}", ttl=2_500)

        elif key == "appearance.theme":
            # Theme already applied by the settings dialog;
            # just repaint tiles and update status.
            for tile in self._grid.all_tiles():
                tile.update()

    # ── Central widget ────────────────────────────────────────────────────────

    def _build_central(self) -> None:
        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._scroll.setFrameShape(QScrollArea.NoFrame)

        self._grid = GridWidget()
        self._grid.setStyleSheet("GridWidget { background-color: #0F0F13; }")

        # Wire all grid signals
        self._grid.launch_requested.connect(self._on_launch)
        self._grid.add_requested.connect(self._on_open_add_dialog)
        self._grid.edit_requested.connect(self._on_edit_requested)
        self._grid.delete_requested.connect(self._on_delete_requested)
        self._grid.order_changed.connect(self._on_order_changed)

        self._scroll.setWidget(self._grid)
        self.setCentralWidget(self._scroll)

    # ── Status bar ────────────────────────────────────────────────────────────

    def _build_statusbar(self) -> None:
        bar = QStatusBar(self)
        bar.setObjectName("statusBar")

        self._status_label = QLabel("Ready")
        bar.addWidget(self._status_label)

        self._grid_info = QLabel()
        self._grid_info.setStyleSheet("color: #383850; font-size: 11px;")
        bar.addPermanentWidget(self._grid_info)

        self.setStatusBar(bar)

    def set_status(self, message: str, ttl: int = 5_000) -> None:
        """Show *message* in the status bar; auto-clear after *ttl* ms."""
        self._status_label.setText(message)
        self._status_timer.start(ttl)

    def _clear_status(self) -> None:
        self._status_label.setText("Ready")

    def _refresh_statusbar(self) -> None:
        n    = self._grid.button_count
        noun = "button" if n == 1 else "buttons"
        cols = self._grid.cols or "—"
        self._grid_info.setText(f"{n} {noun}  ·  {self._grid.rows} × {cols}")
        self.setWindowTitle(f"ShortBoy  —  {n} {noun}")

    # ── Storage → UI ──────────────────────────────────────────────────────────

    def _load_from_storage(self) -> None:
        """Read JSON → rebuild grid → refresh status bar."""
        launchers = self._storage.load_launchers()
        self._grid.load_buttons(launchers)
        self._refresh_statusbar()

        n = len(launchers)
        if n:
            self.set_status(f"Loaded {n} launcher{'s' if n != 1 else ''}.", ttl=4_000)
        else:
            self.set_status(
                "No launchers yet — click  ＋ Add Button  or press Ctrl+N.",
                ttl=8_000,
            )

    # ── Dialog: Add ───────────────────────────────────────────────────────────

    def _on_open_add_dialog(self) -> None:
        dlg = AddButtonDialog(parent=self)
        if dlg.exec() != AddButtonDialog.Accepted:
            self.set_status("Cancelled.", ttl=2_000)
            return

        entry = self._storage.add_launcher(dlg.result_data())
        if entry is None:
            self.set_status("⚠  Failed to save — check logs.", ttl=6_000)
            return

        self._load_from_storage()
        self.set_status(f"Added \u2018{entry['label']}\u2019.")

    # ── Dialog: Edit ──────────────────────────────────────────────────────────

    def _on_edit_requested(self, data: dict) -> None:
        dlg = AddButtonDialog(parent=self, data=data)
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

        self._load_from_storage()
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

        self._load_from_storage()
        self.set_status(f"Deleted \u2018{label}\u2019.")

    def _confirm_delete(self, label: str) -> bool:
        """Inline styled confirmation dialog. Returns True if user confirms."""
        from PySide6.QtWidgets import (
            QDialog, QFrame, QHBoxLayout, QLabel,
            QPushButton, QVBoxLayout,
        )

        dlg = QDialog(self)
        dlg.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        dlg.setFixedSize(340, 162)
        dlg.setStyleSheet("""
            QDialog {
                background: #12121A;
                border: 1px solid #2A2A40;
                border-radius: 10px;
            }
            QLabel { color: #C0C0D8; font-size: 12px; background: transparent; }
            #ttl   { font-size: 13px; font-weight: 600; color: #E0E0F0; }
            QPushButton {
                border-radius: 7px; padding: 6px 20px;
                font-size: 12px; font-weight: 500;
            }
            #keep {
                background: #1A1A28; color: #6868A0;
                border: 1px solid #252538;
            }
            #keep:hover { background: #222238; color: #9090C0; }
            #del  {
                background: #5C1818; color: #F0A0A0;
                border: 1px solid #9A2828;
            }
            #del:hover  { background: #782020; color: #FFB8B8; }
        """)

        root = QVBoxLayout(dlg)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)

        ttl = QLabel("Delete launcher?")
        ttl.setObjectName("ttl")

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

        root.addWidget(ttl)
        root.addWidget(body)
        root.addLayout(row)

        return dlg.exec() == QDialog.Accepted

    # ── Launch ────────────────────────────────────────────────────────────────

    def _on_launch(self, data: dict) -> None:
        result = do_launch(data)
        if result.success:
            self.set_status(f"▶  {result.message}")
            launcher_id = data.get("id", "")
            if launcher_id:
                self._recents.add(launcher_id, label=data.get("label", ""))
                self._refresh_tray_recents()
        else:
            self.set_status(f"⚠  {result.message}", ttl=6_000)
            ErrorToast.show_in(
                parent=self.centralWidget(),
                title=result.message,
                detail=result.detail,
            )

    def _refresh_tray_recents(self) -> None:
        """Push the current recent-launcher list into the tray submenu."""
        if not hasattr(self, "_tray"):
            return
        all_launchers   = self._storage.load_launchers()
        recent_launchers = self._recents.get_recent_launchers(all_launchers)
        self._tray.update_recents(recent_launchers)

    # ── Reorder ───────────────────────────────────────────────────────────────

    def _on_order_changed(self, ordered_ids: list) -> None:
        """Silently persist new button order — no grid rebuild needed."""
        self._storage.reorder(ordered_ids)
        self.set_status("Order saved.", ttl=2_000)

    # ── Tray ──────────────────────────────────────────────────────────────────

    def _setup_tray(self) -> None:
        """Create the system-tray icon and connect its signals."""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return

        self._tray = TrayIcon(parent=self)
        self._tray.show_requested.connect(self._on_tray_show)
        self._tray.quit_requested.connect(self._on_tray_quit)
        self._tray.launch_requested.connect(self._on_launch)

        # Populate recents from persisted history on startup
        self._refresh_tray_recents()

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

    # ── Resize: reposition toast if visible ──────────────────────────────────

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        canvas = self.centralWidget()
        if canvas:
            for child in canvas.findChildren(ErrorToast):
                child._position_in_parent()