"""Shared application settings, theme, layout, and single-instance helpers."""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtGui import QColor
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

log = logging.getLogger(__name__)


# Design tokens
BG_VOID = "#08080E"
BG_BASE = "#0F0F13"
BG_CARD = "#16161F"
BG_RAISED = "#1C1C28"
BG_HOVER = "#1F1F30"
BG_PRESS = "#101018"
BG_INPUT = "#0D0D16"

BORDER_FAINT = "#1A1A2A"
BORDER_SUBTLE = "#222235"
BORDER_NORMAL = "#2A2A40"
BORDER_STRONG = "#383858"

TEXT_PRIMARY = "#E2E2F2"
TEXT_SECONDARY = "#9898B2"
TEXT_MUTED = "#525268"
TEXT_DISABLED = "#303045"

ACCENT = "#5E6AD2"
ACCENT_HOVER = "#7480E8"
ACCENT_DIM = "#23264A"
ACCENT_SURFACE = "#191C38"

ERROR_BG = "#160C0C"
ERROR_BORDER = "#7A2020"
ERROR_TEXT = "#E08080"
SUCCESS_TEXT = "#68C78A"
WARNING_TEXT = "#E8B84A"

C_BG_BASE = QColor(BG_BASE)
C_BG_CARD = QColor(BG_CARD)
C_BG_HOVER = QColor(BG_HOVER)
C_BG_PRESS = QColor(BG_PRESS)
C_BORDER = QColor(BORDER_SUBTLE)
C_BORDER_HVR = QColor(BORDER_STRONG)
C_TEXT_PRIMARY = QColor(TEXT_PRIMARY)
C_TEXT_MUTED = QColor(TEXT_MUTED)
C_ACCENT = QColor(ACCENT)
C_ACCENT_DIM = QColor(ACCENT_DIM)

GRID_MARGIN = 24
GRID_SPACING = 12
CARD_RADIUS = 14
DIALOG_RADIUS = 12

DUR_HOVER = 160
DUR_TOAST_IN = 220
DUR_TOAST_LIFE = 4_000
DUR_WINDOW_IN = 280

BUTTON_ACCENTS: list[str] = [
    "#5E6AD2",
    "#26B5CE",
    "#48BB78",
    "#F6895A",
    "#E879A4",
    "#A78BFA",
    "#ECC94B",
    "#38BDF8",
]


# Tile sizing
class TileSize(Enum):
    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"


@dataclass(frozen=True)
class TileConfig:
    """All dimension tokens for one tile-size preset."""

    name: str
    tile_min_w: int
    tile_pref_w: int
    tile_pref_h: int
    icon_ratio: float
    icon_max_px: int
    label_size: int
    spacing: int
    margin: int
    tile_abs_min: int


CONFIGS: dict[TileSize, TileConfig] = {
    TileSize.SMALL: TileConfig("Small", 72, 90, 90, 0.30, 34, 8, 8, 16, 56),
    TileSize.MEDIUM: TileConfig("Medium", 100, 130, 130, 0.36, 58, 9, 14, 24, 80),
    TileSize.LARGE: TileConfig("Large", 148, 178, 178, 0.38, 80, 11, 18, 28, 100),
}

_current: TileSize = TileSize.MEDIUM


def get_size() -> TileSize:
    return _current


def get_config() -> TileConfig:
    return CONFIGS[_current]


def set_size(size: TileSize) -> None:
    global _current
    _current = size


def config_for(size: TileSize) -> TileConfig:
    return CONFIGS[size]


# Persistent QSettings
_ORG = "ShortBoyApp"
_APP = "ShortBoy"


class SettingsManager:
    """Persistent key/value store backed by QSettings."""

    def __init__(self) -> None:
        self._qs = QSettings(_ORG, _APP)

    def get(self, key: str, default: Any = None) -> Any:
        return self._qs.value(key, default)

    def get_bool(self, key: str, default: bool = False) -> bool:
        raw = self._qs.value(key, default)
        if isinstance(raw, bool):
            return raw
        return str(raw).lower() in ("true", "1", "yes")

    def get_int(self, key: str, default: int = 0) -> int:
        try:
            return int(self._qs.value(key, default))
        except (TypeError, ValueError):
            return default

    def set(self, key: str, value: Any) -> None:
        self._qs.setValue(key, value)
        self._qs.sync()

    def remove(self, key: str) -> None:
        self._qs.remove(key)
        self._qs.sync()

    def all_keys(self) -> list[str]:
        return self._qs.allKeys()

    def __repr__(self) -> str:
        return f"<SettingsManager org={_ORG!r} app={_APP!r} keys={self.all_keys()}>"


# Theme management
_THEMES_DIR = Path(__file__).parent / "themes"
_SUPPORTED_THEME_IDS = ("light", "dark", "glass", "liquid")

_THEME_FALLBACKS: dict[str, str] = {
    "button-bg": "#16161F",
    "button-bg-hover": "#1F1F30",
    "button-bg-press": "#101018",
    "button-border": "#252535",
    "button-text": "#7878A0",
    "button-text-hover": "#E0E0F2",
    "button-radius": "14",
    "canvas-bg": "#0F0F13",
    "canvas-background": "{{canvas-bg}}",
    "card-bg": "#16161F",
    "accent": "#5E6AD2",
    "accent-text": "#FFFFFF",
    "accent-dim": "#23264A",
    "add-bg": "#14141E",
    "add-bg-hover": "#1C1C2E",
    "add-border": "#1A1A2A",
    "placeholder-bg": "#0F0F13",
    "placeholder-border": "#222232",
    "placeholder-plus": "#282838",
    "text-primary": "#E2E2F2",
    "text-secondary": "#9898B2",
    "text-muted": "#525268",
    "font-family": "Segoe UI, Inter, sans-serif",
}

_VAR_RE = re.compile(r"\{\{([\w-]+)\}\}")


class ThemeManager(QObject):
    """Owns the active theme and applies its stylesheet to the application."""

    theme_changed: Signal = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._theme_id = "dark"
        self._vars: dict[str, str] = dict(_THEME_FALLBACKS)
        self._qss = ""

    @property
    def current_theme_id(self) -> str:
        return self._theme_id

    def load_theme(
        self,
        theme_id: str,
        app: QApplication | None = None,
    ) -> bool:
        if theme_id not in _SUPPORTED_THEME_IDS:
            log.error("Unsupported theme '%s'", theme_id)
            return False

        theme_dir = _THEMES_DIR / theme_id
        json_path = theme_dir / "theme.json"
        qss_path = theme_dir / "style.qss"

        if not qss_path.exists():
            qss_path = _THEMES_DIR / "dark" / "style.qss"

        if not json_path.exists() or not qss_path.exists():
            log.error("Theme '%s' not found at %s", theme_id, theme_dir)
            return False

        try:
            meta = json.loads(json_path.read_text(encoding="utf-8"))
            raw_vars: dict[str, str] = meta.get("variables", {})
            resolved = self._resolve_refs({**_THEME_FALLBACKS, **raw_vars})
            final_qss = self._substitute(qss_path.read_text(encoding="utf-8"), resolved)

            self._theme_id = theme_id
            self._vars = resolved
            self._qss = final_qss

            if app is None:
                app = QApplication.instance()
            if app:
                app.setStyleSheet(final_qss)

            log.info("Theme loaded: %s (%s)", meta.get("name", theme_id), theme_id)
            self.theme_changed.emit(theme_id)
            return True
        except Exception as exc:
            log.error("Failed to load theme '%s': %s", theme_id, exc)
            return False

    def available_themes(self) -> list[dict[str, str]]:
        result = []
        if not _THEMES_DIR.exists():
            return result
        for directory in sorted(_THEMES_DIR.iterdir()):
            if not directory.is_dir():
                continue
            metadata = directory / "theme.json"
            if not metadata.exists() or directory.name not in _SUPPORTED_THEME_IDS:
                continue
            try:
                meta = json.loads(metadata.read_text(encoding="utf-8"))
                theme_id = meta.get("id", directory.name)
                if theme_id not in _SUPPORTED_THEME_IDS:
                    continue
                result.append({
                    "id": theme_id,
                    "name": meta.get("name", directory.name),
                })
            except Exception:
                pass
        theme_order = {
            theme_id: index
            for index, theme_id in enumerate(_SUPPORTED_THEME_IDS)
        }
        return sorted(result, key=lambda theme: theme_order[theme["id"]])

    def get_var(self, name: str, fallback: str = "") -> str:
        return self._vars.get(name, _THEME_FALLBACKS.get(name, fallback))

    def render_stylesheet(self, stylesheet: str) -> str:
        return self._substitute(stylesheet, self._vars)

    def get_color(self, name: str, fallback: str = "#808080") -> QColor:
        return QColor(self.get_var(name, fallback))

    def get_int(self, name: str, fallback: int = 0) -> int:
        try:
            return int(self.get_var(name, str(fallback)))
        except (ValueError, TypeError):
            return fallback

    @staticmethod
    def _substitute(text: str, variables: dict[str, str]) -> str:
        def replace(match: re.Match) -> str:
            return variables.get(match.group(1), match.group(0))
        return _VAR_RE.sub(replace, text)

    @staticmethod
    def _resolve_refs(variables: dict[str, str]) -> dict[str, str]:
        resolved = dict(variables)
        for _ in range(2):
            for key, value in resolved.items():
                resolved[key] = _VAR_RE.sub(
                    lambda match, values=resolved: values.get(match.group(1), match.group(0)),
                    value,
                )
        return resolved

    def list_themes(self) -> list[tuple[str, str]]:
        result = []
        for theme_id in _SUPPORTED_THEME_IDS:
            directory = _THEMES_DIR / theme_id
            if directory.is_dir() and (directory / "theme.json").exists():
                result.append((str(directory), f"themes/{directory.name}"))
        return result


_theme_manager: ThemeManager | None = None


def get_theme_manager() -> ThemeManager:
    global _theme_manager
    if _theme_manager is None:
        _theme_manager = ThemeManager()
    return _theme_manager


# Single-instance guard
_SOCKET_NAME = "ShortBoyApp_Instance_v1"
_CONNECT_TIMEOUT_MS = 1_000


class SingleInstanceGuard(QObject):
    """Forward show requests from secondary instances to the primary process."""

    show_requested: Signal = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._server: QLocalServer | None = None

    def try_acquire(self) -> bool:
        if self._ping_existing():
            log.info("SingleInstance: another instance found — show request sent")
            return False
        return self._start_server()

    def release(self) -> None:
        if self._server:
            self._server.close()
            QLocalServer.removeServer(_SOCKET_NAME)
            self._server = None
            log.debug("SingleInstance: server released")

    def _ping_existing(self) -> bool:
        sock = QLocalSocket()
        sock.connectToServer(_SOCKET_NAME)
        if not sock.waitForConnected(_CONNECT_TIMEOUT_MS):
            return False
        sock.write(b"show\n")
        sock.flush()
        sock.waitForBytesWritten(500)
        sock.disconnectFromServer()
        return True

    def _start_server(self) -> bool:
        QLocalServer.removeServer(_SOCKET_NAME)
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._handle_connection)
        if not self._server.listen(_SOCKET_NAME):
            log.warning(
                "SingleInstance: could not start server (%s) — "
                "running without single-instance protection",
                self._server.errorString(),
            )
            self._server = None
            return True
        log.debug("SingleInstance: server listening on '%s'", _SOCKET_NAME)
        return True

    def _handle_connection(self) -> None:
        conn = self._server.nextPendingConnection()
        if conn is None:
            return
        conn.waitForReadyRead(300)
        data = bytes(conn.readAll()).strip()
        conn.disconnectFromServer()
        if data == b"show":
            log.info("SingleInstance: show request received from secondary instance")
            self.show_requested.emit()
