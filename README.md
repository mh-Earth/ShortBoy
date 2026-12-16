# ShortBoy

A modern Windows desktop launcher — add shortcuts to apps and websites, 
organised in a responsive grid. Built with Python and PySide6.

---

## Features

| Feature | Details |
|---|---|
| Launcher tiles | Open websites in default browser or run `.exe` / commands |
| Add / Edit / Delete | Full CRUD via a polished dialog |
| Website icons | Downloads the largest declared site icon (or `/favicon.ico`) when adding a URL without a custom icon; refresh from the edit dialog or launcher context menu |
| Categories | Assign launchers, filter from the left sidebar, and manage names in Settings |
| Drag-and-drop | Reorder tiles, including across categories in All view — order saved automatically |
| Launcher names | Show or hide tile labels in Appearance settings |
| Data backup | Export and restore launchers and app settings with JSON from General settings |
| Status bar | Shows transient feedback and a compact launcher/category summary |
| SQLite persistence | Launcher data and app settings stored in the per-user app-data folder |
| Auto-expanding grid | Adds rows when all slots are filled |
| Error dialogs | Standard Windows-style dialogs for errors |
| Themes | Choose Light, Dark, Modern Glass, or Liquid Glass |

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
ShortBoy/
├── main.py              Qt entry point, app bootstrap, single-instance guard
├── app_support.py       Shared design tokens, themes, tile sizing, QSettings
├── dialogs/             Add/edit launcher, category, and settings dialogs
├── logic/launcher.py    URL and application launch execution
├── storage/             SQLite database and legacy JSON migration
├── ui/                  Main window, tray icon, and error notifications
├── widgets/             Launcher tiles, grid, and reusable controls
├── assets/              Global stylesheet
├── themes/              Theme metadata and stylesheets
└── data/                SQLite database, legacy JSON files, and cached icons
```

---

## Architecture

```
main.py
  ├── app_support.py                    ← shared app settings, themes, layout
  └── MainWindow (ui/)
        ├── DatabaseManager (storage/)   ← owns launcher and settings persistence
        ├── GridWidget  (widgets/)       ← owns layout
        │     ├── LauncherButton ×N      ← drag source + drop target
        │     ├── AddButtonTile  ×1      ← always last filled slot
        │     └── PlaceholderTile ×M    ← empty slots
        ├── AddButtonDialog (dialogs/)   ← add / edit form
        ├── Error dialogs (ui/)           ← standard platform dialogs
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

## Data Storage

Launcher records and application configuration are stored in
`shortboy.db` inside the per-user application data folder. On Windows this is
`%LOCALAPPDATA%\ShortBoy`; on macOS it is
`~/Library/Application Support/ShortBoy`; on Linux it is
`$XDG_DATA_HOME/shortboy` (or `~/.local/share/shortboy`). Data from the previous
in-install location is migrated on first launch. Legacy `launchers.json` and
`config.json` files are imported automatically and left in place as recovery
copies.

| Field | Values | Notes |
|---|---|---|
| `type` | `"url"` \| `"app"` | Determines launch strategy |
| `icon` | file path or `""` | URL launchers download the largest declared site icon (or `/favicon.ico`); initials are used if unavailable |
| `category` | category name | Defaults to `"Uncategorized"` for older entries |
| `position` | integer | Grid slot order (0-based) |

SQLite is not encrypted by default; the database file is protected only by
the operating system's file permissions.

Open the category sidebar from the top toolbar to filter launchers by category
or choose **All**. Manage category names from Settings. Renaming a category
updates its launchers; removing one moves those launchers to `Uncategorized`.

---

## Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+N` | Open Add Button dialog |
| `Esc` | Close any open dialog |
| Right-click tile | Edit / Delete; refresh website icon for URL launchers |

---

## Build the Windows Installer

Install the project dependencies and Inno Setup 6, then run these commands
from the project directory:

```powershell
python -m pip install .
python -m PyInstaller --noconfirm --clean --distpath dist\release --workpath build\release main.spec
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" .\ShortBoy.iss
```

The installer is written to `dist\installer\ShortBoy-Setup.exe`. It installs
per-user under `%LOCALAPPDATA%\Programs\ShortBoy`.