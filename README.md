# ShortBoy

A modern Windows desktop launcher — add shortcuts to apps and websites, 
organised in a responsive grid. Built with Python and PySide6.

---

## Features

| Feature | Details |
|---|---|
| Launcher tiles | Open websites in default browser or run `.exe` / commands |
| Add / Edit / Delete | Full CRUD via a polished dialog |
| Drag-and-drop | Reorder tiles — order saved automatically |
| JSON persistence | Data stored in `data/launchers.json` |
| Auto-expanding grid | Adds rows when all slots are filled |
| Error toasts | Non-blocking animated notifications on launch failure |
| Dark theme | Consistent dark UI with accent animations |

---

## Requirements

- Python 3.11 or newer
- Windows 10 / 11 (primary target; macOS and Linux work with minor differences)

---

## Installation

```bash
# 1. Clone or download the project
cd launcher

# 2. Create a virtual environment (recommended)
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS / Linux

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run
python main.py
```

---

## Project Structure

```
launcher/
│
├── main.py                    Entry point — hi-DPI, font, fade-in, logging
│
├── requirements.txt           pip dependencies (PySide6)
│
├── assets/
│   └── style.qss              Global dark-theme stylesheet
│
├── data/                      Created automatically on first run
│   └── launchers.json         Persisted launcher entries
│
├── dialogs/
│   └── add_button_dialog.py   Add / Edit dialog — type toggle, validation,
│                              file pickers, returns result_data()
│
├── logic/
│   └── launcher.py            Pure execution engine — URL (webbrowser) and
│                              app (os.startfile / subprocess) launching;
│                              returns LaunchResult, never raises
│
├── storage/
│   └── json_manager.py        JSON persistence — atomic writes, corruption
│                              recovery, CRUD helpers, reorder support
│
├── ui/
│   ├── main_window.py         Top-level window — owns storage, wires all
│   │                          signals, auto-clearing status bar
│   └── error_toast.py         Animated floating error notification
│
├── utils/
│   └── constants.py           Design tokens — colours, spacing, durations
│                              (single source of truth for all widgets)
│
└── widgets/
    ├── add_button_tile.py     Permanent "+ Add Button" CTA tile
    ├── grid_widget.py         Responsive R×C grid — load, swap, auto-expand
    ├── launcher_button.py     Launcher tile — hover anim, drag-drop, context menu
    └── placeholder_tile.py    Empty slot with animated dashed border
```

---

## Architecture

```
main.py
  └── MainWindow (ui/)
        ├── JsonManager (storage/)       ← owns persistence
        ├── GridWidget  (widgets/)       ← owns layout
        │     ├── LauncherButton ×N      ← drag source + drop target
        │     ├── AddButtonTile  ×1      ← always last filled slot
        │     └── PlaceholderTile ×M    ← empty slots
        ├── AddButtonDialog (dialogs/)   ← add / edit form
        ├── ErrorToast (ui/)             ← non-blocking error popup
        └── launcher.launch() (logic/)  ← URL / app execution
```

### Signal chain

```
LauncherButton.clicked           → MainWindow._on_launch()
LauncherButton.edit_requested    → MainWindow._on_edit_requested()
LauncherButton.delete_requested  → MainWindow._on_delete_requested()
LauncherButton.swap_requested    → GridWidget._on_swap_requested()
                                      → GridWidget.order_changed
                                          → MainWindow._on_order_changed()
AddButtonTile.add_requested      → MainWindow._on_open_add_dialog()
```

---

## Data Format

`data/launchers.json`:

```json
{
  "version": 1,
  "launchers": [
    {
      "id":         "550e8400-e29b-41d4-a716-446655440000",
      "label":      "GitHub",
      "target":     "https://github.com",
      "type":       "url",
      "icon":       "",
      "position":   0,
      "created_at": "2024-01-01T12:00:00",
      "updated_at": "2024-01-01T12:00:00"
    }
  ]
}
```

| Field | Values | Notes |
|---|---|---|
| `type` | `"url"` \| `"app"` | Determines launch strategy |
| `icon` | file path or `""` | If empty, initials are auto-generated |
| `position` | integer | Grid slot order (0-based) |

---

## Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+N` | Open Add Button dialog |
| `Esc` | Close any open dialog |
| Right-click tile | Edit / Delete context menu |