"""
utils/constants.py
Design-token registry — import from here instead of hard-coding values.

All widgets and dialogs share these tokens so changing one value
propagates everywhere automatically.
"""
from __future__ import annotations
from PySide6.QtGui import QColor

# ── Background layers (darkest → lightest) ─────────────────────────────────
BG_VOID        = "#08080E"   # deepest void (window chrome)
BG_BASE        = "#0F0F13"   # canvas / scroll-area background
BG_CARD        = "#16161F"   # toolbar, dialog header/footer, card base
BG_RAISED      = "#1C1C28"   # menus, toggle pill, input bg
BG_HOVER       = "#1F1F30"   # card hover
BG_PRESS       = "#101018"   # card pressed
BG_INPUT       = "#0D0D16"   # text-input background

# ── Border shades ───────────────────────────────────────────────────────────
BORDER_FAINT   = "#1A1A2A"   # barely-there separator
BORDER_SUBTLE  = "#222235"   # default card/input border
BORDER_NORMAL  = "#2A2A40"   # dialog chrome
BORDER_STRONG  = "#383858"   # hover state

# ── Text hierarchy ──────────────────────────────────────────────────────────
TEXT_PRIMARY   = "#E2E2F2"   # headings, active labels
TEXT_SECONDARY = "#9898B2"   # body, descriptions
TEXT_MUTED     = "#525268"   # placeholders, hints
TEXT_DISABLED  = "#303045"   # truly disabled

# ── Accent (indigo) ─────────────────────────────────────────────────────────
ACCENT         = "#5E6AD2"
ACCENT_HOVER   = "#7480E8"
ACCENT_DIM     = "#23264A"   # low-alpha surface
ACCENT_SURFACE = "#191C38"   # background wash

# ── Semantic ────────────────────────────────────────────────────────────────
ERROR_BG       = "#160C0C"
ERROR_BORDER   = "#7A2020"
ERROR_TEXT     = "#E08080"
SUCCESS_TEXT   = "#68C78A"
WARNING_TEXT   = "#E8B84A"

# ── QColor convenience objects (used in custom-paint widgets) ───────────────
C_BG_BASE      = QColor(BG_BASE)
C_BG_CARD      = QColor(BG_CARD)
C_BG_HOVER     = QColor(BG_HOVER)
C_BG_PRESS     = QColor(BG_PRESS)
C_BORDER       = QColor(BORDER_SUBTLE)
C_BORDER_HVR   = QColor(BORDER_STRONG)
C_TEXT_PRIMARY = QColor(TEXT_PRIMARY)
C_TEXT_MUTED   = QColor(TEXT_MUTED)
C_ACCENT       = QColor(ACCENT)
C_ACCENT_DIM   = QColor(ACCENT_DIM)

# ── Layout ──────────────────────────────────────────────────────────────────
GRID_MARGIN    = 24      # px — canvas edge inset
GRID_SPACING   = 12      # px — gap between tiles
CARD_RADIUS    = 14      # px — tile corner radius
DIALOG_RADIUS  = 12      # px — dialog corner radius

# ── Animation durations (ms) ────────────────────────────────────────────────
DUR_HOVER      = 160     # button hover in/out
DUR_TOAST_IN   = 220     # error toast fade-in
DUR_TOAST_LIFE = 4_000   # ms before toast auto-dismisses
DUR_WINDOW_IN  = 280     # app window fade-in

# ── Accent palette for launcher buttons ─────────────────────────────────────
BUTTON_ACCENTS: list[str] = [
    "#5E6AD2",   # indigo
    "#26B5CE",   # cyan
    "#48BB78",   # emerald
    "#F6895A",   # orange
    "#E879A4",   # rose
    "#A78BFA",   # violet
    "#ECC94B",   # amber
    "#38BDF8",   # sky
]