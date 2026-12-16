"""
utils/theme_manager.py

Dynamic theme system.  Each theme lives in themes/<id>/ and contains:
  theme.json  — metadata + variable map (colours, radii, font)
  style.qss   — complete Qt stylesheet with {{variable}} placeholders

Usage
-----
    from utils.theme_manager import get_theme_manager
    tm = get_theme_manager()

    # Load a theme (call once at startup, or on user switch)
    tm.load_theme("dark", app=QApplication.instance())

    # Read variables in custom paintEvent
    bg     = tm.get_color("button-bg")
    radius = tm.get_int  ("button-radius", 14)

    # React to theme changes
    tm.theme_changed.connect(lambda _: self.update())
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from PySide6.QtGui     import QColor
from PySide6.QtCore    import QObject, Signal
from PySide6.QtWidgets import QApplication

log = logging.getLogger(__name__)

_THEMES_DIR = Path(__file__).parent.parent / "themes"

# ── Fallback values if a variable is missing from a theme ─────────────────────
_FALLBACKS: dict[str, str] = {
    "button-bg"          : "#16161F",
    "button-bg-hover"    : "#1F1F30",
    "button-bg-press"    : "#101018",
    "button-border"      : "#252535",
    "button-text"        : "#7878A0",
    "button-text-hover"  : "#E0E0F2",
    "button-radius"      : "14",
    "canvas-bg"          : "#0F0F13",
    "card-bg"            : "#16161F",
    "accent"             : "#5E6AD2",
    "accent-dim"         : "#23264A",
    "add-bg"             : "#14141E",
    "add-bg-hover"       : "#1C1C2E",
    "add-border"         : "#1A1A2A",
    "placeholder-bg"     : "#0F0F13",
    "placeholder-border" : "#222232",
    "placeholder-plus"   : "#282838",
    "text-primary"       : "#E2E2F2",
    "text-secondary"     : "#9898B2",
    "text-muted"         : "#525268",
    "font-family"        : "Segoe UI, Inter, sans-serif",
}

_VAR_RE = re.compile(r"\{\{([\w-]+)\}\}")


# ─────────────────────────────────────────────────────────────────────────────

class ThemeManager(QObject):
    """
    Singleton that owns the active theme state.
    Custom-painted widgets call get_color()/get_int() inside paintEvent;
    standard Qt widgets are styled via QApplication.setStyleSheet().
    """

    theme_changed: Signal = Signal(str)   # emits theme_id after a successful load

    def __init__(self) -> None:
        super().__init__()
        self._theme_id: str = "dark"
        self._vars    : dict[str, str] = dict(_FALLBACKS)
        self._qss     : str = ""

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def current_theme_id(self) -> str:
        return self._theme_id

    def load_theme(
        self,
        theme_id : str,
        app      : QApplication | None = None,
    ) -> bool:
        """
        Load theme files, substitute variables, and apply the QSS.

        Parameters
        ----------
        theme_id : folder name inside themes/
        app      : if provided, setStyleSheet() is called on it

        Returns True on success, False if files are missing/corrupt.
        """
        theme_dir = _THEMES_DIR / theme_id
        json_path = theme_dir / "theme.json"
        qss_path  = theme_dir / "style.qss"

        if not json_path.exists() or not qss_path.exists():
            log.error("Theme '%s' not found at %s", theme_id, theme_dir)
            return False

        try:
            meta = json.loads(json_path.read_text(encoding="utf-8"))
            raw_vars: dict[str, str] = meta.get("variables", {})

            # Build variable map: fallbacks → theme overrides → resolve refs
            merged = {**_FALLBACKS, **raw_vars}
            resolved = self._resolve_refs(merged)

            raw_qss = qss_path.read_text(encoding="utf-8")
            final_qss = self._substitute(raw_qss, resolved)

            self._theme_id = theme_id
            self._vars     = resolved
            self._qss      = final_qss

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
        """
        Return metadata for every valid theme in the themes/ directory.
        Sorted by display name.  Each dict has keys: id, name.
        """
        result = []
        if not _THEMES_DIR.exists():
            return result
        for d in sorted(_THEMES_DIR.iterdir()):
            if not d.is_dir():
                continue
            jp = d / "theme.json"
            if not jp.exists():
                continue
            try:
                meta = json.loads(jp.read_text(encoding="utf-8"))
                result.append({
                    "id"  : meta.get("id",   d.name),
                    "name": meta.get("name", d.name),
                })
            except Exception:
                pass
        return sorted(result, key=lambda t: t["name"])

    # ── Variable access ───────────────────────────────────────────────────────

    def get_var(self, name: str, fallback: str = "") -> str:
        return self._vars.get(name, _FALLBACKS.get(name, fallback))

    def get_color(self, name: str, fallback: str = "#808080") -> QColor:
        return QColor(self.get_var(name, fallback))

    def get_int(self, name: str, fallback: int = 0) -> int:
        try:
            return int(self.get_var(name, str(fallback)))
        except (ValueError, TypeError):
            return fallback

    # ── Private helpers ───────────────────────────────────────────────────────

    @staticmethod
    def _substitute(text: str, variables: dict[str, str]) -> str:
        """Replace {{variable}} placeholders with their values."""
        def _rep(m: re.Match) -> str:
            return variables.get(m.group(1), m.group(0))
        return _VAR_RE.sub(_rep, text)

    @staticmethod
    def _resolve_refs(variables: dict[str, str]) -> dict[str, str]:
        """
        Resolve cross-references inside variables (e.g. value = "{{accent}}").
        Two passes handle one level of nesting.
        """
        resolved = dict(variables)
        for _ in range(2):
            for key, val in resolved.items():
                resolved[key] = _VAR_RE.sub(
                    lambda m, r=resolved: r.get(m.group(1), m.group(0)), val
                )
        return resolved
    
    # list themes for PyInstaller
    def list_themes(self) -> list[tuple[str, str]]:
        """
        Return a list of (source, target) paths for all themes, suitable for
        PyInstaller's datas= argument.  The source is the theme folder path,
        and the target is the relative path inside the bundled app.
        """
        result = []
        if not _THEMES_DIR.exists():
            return result
        for d in _THEMES_DIR.iterdir():
            if d.is_dir() and (d / "theme.json").exists() and (d / "style.qss").exists():
                result.append((str(d), f"themes/{d.name}"))
        return result


# ── Singleton accessor ────────────────────────────────────────────────────────

_instance: ThemeManager | None = None


def get_theme_manager() -> ThemeManager:
    """Return the application-wide ThemeManager singleton."""
    global _instance
    if _instance is None:
        _instance = ThemeManager()
    return _instance