"""
utils/tile_size.py

Centralised tile-size system.

Usage
-----
    from utils.tile_size import get_config, set_size, TileSize

    cfg = get_config()
    tile_w = cfg.tile_pref_w    # preferred tile width
    icon_d = int(h * cfg.icon_ratio)

    set_size(TileSize.LARGE)   # switch globally, then reload the grid

Presets
-------
    Small  — compact, shows many tiles per row
    Medium — default balanced size
    Large  — spacious, fewer columns, bigger icons
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class TileSize(Enum):
    SMALL  = "small"
    MEDIUM = "medium"
    LARGE  = "large"


@dataclass(frozen=True)
class TileConfig:
    """All dimension tokens for one size preset."""

    name        : str    # display label ("Small" / "Medium" / "Large")

    # Tile geometry
    tile_min_w  : int    # minimum tile width  — used for column calculation
    tile_pref_w : int    # preferred tile width  (sizeHint)
    tile_pref_h : int    # preferred tile height (sizeHint)

    # Icon inside the tile
    icon_ratio  : float  # icon circle diameter as fraction of min(tile_w, tile_h)
    icon_max_px : int    # hard cap on icon diameter in pixels

    # Typography
    label_size  : int    # font size (pt) for the button label

    # Layout
    spacing     : int    # gap between tiles in the grid (px)
    margin      : int    # canvas edge inset (px)

    # Minimum tile size — tiles never rendered below this
    tile_abs_min: int    # absolute minimum side length (px)


# ── Presets ───────────────────────────────────────────────────────────────────

CONFIGS: dict[TileSize, TileConfig] = {
    TileSize.SMALL: TileConfig(
        name        = "Small",
        tile_min_w  = 72,
        tile_pref_w = 90,
        tile_pref_h = 90,
        icon_ratio  = 0.30,
        icon_max_px = 34,
        label_size  = 8,
        spacing     = 8,
        margin      = 16,
        tile_abs_min= 56,
    ),
    TileSize.MEDIUM: TileConfig(
        name        = "Medium",
        tile_min_w  = 100,
        tile_pref_w = 130,
        tile_pref_h = 130,
        icon_ratio  = 0.36,
        icon_max_px = 58,
        label_size  = 9,
        spacing     = 14,
        margin      = 24,
        tile_abs_min= 80,
    ),
    TileSize.LARGE: TileConfig(
        name        = "Large",
        tile_min_w  = 148,
        tile_pref_w = 178,
        tile_pref_h = 178,
        icon_ratio  = 0.38,
        icon_max_px = 80,
        label_size  = 11,
        spacing     = 18,
        margin      = 28,
        tile_abs_min= 100,
    ),
}

# ── Module-level state ────────────────────────────────────────────────────────

_current: TileSize = TileSize.MEDIUM


# ── Public API ────────────────────────────────────────────────────────────────

def get_size() -> TileSize:
    """Return the currently active TileSize enum value."""
    return _current


def get_config() -> TileConfig:
    """Return the TileConfig for the currently active size."""
    return CONFIGS[_current]


def set_size(size: TileSize) -> None:
    """Switch the global tile size. Call grid.load_buttons() afterwards."""
    global _current
    _current = size


def config_for(size: TileSize) -> TileConfig:
    """Return the TileConfig for an explicit size (read-only lookup)."""
    return CONFIGS[size]