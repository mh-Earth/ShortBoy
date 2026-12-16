<p align="center">
  <img src="icon.png" alt="ShortBoy app icon" width="112">
</p>

<h1 align="center">ShortBoy</h1>

<p align="center">
  A lightweight desktop launcher for the apps and websites you use every day.
</p>

ShortBoy keeps your shortcuts organized in a customizable grid. Add desktop
applications and websites, group them into categories, and launch them from one
place.

## Features

- **One-click launching:** Open websites in your default browser or start
  applications and commands.
- **Flexible organization:** Create categories, filter the launcher, and
  reorder tiles with drag and drop.
- **Website icons:** Fetch website favicons automatically and refresh them when
  needed. Tiles fall back to a letter icon when no favicon is available.
- **Personalized appearance:** Choose Light, Dark, Modern Glass, or Liquid
  Glass themes; adjust tile size and show or hide tile labels.
- **Local data and backups:** Store launcher information locally and export or
  restore launcher data and settings with JSON.
- **Windows integration:** Use the system tray, single-instance behavior, and
  standard Windows-style error dialogs.

## Requirements

- Windows 10 or 11 (primary supported platform)
- Python 3.11 or later to run from source
- PySide6 (installed automatically with the project dependencies)

macOS and Linux have per-user data paths, but are not regularly tested.

## Run from source

Clone the repository and enter its directory:

```powershell
git clone https://github.com/mh-Earth/ShortBoy.git
cd ShortBoy
```

Then create a virtual environment, install PySide6, and start the application:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install "PySide6>=6.11.0"
.\.venv\Scripts\python.exe main.py
```

On macOS or Linux, activate the virtual environment with
`source .venv/bin/activate`, then run
`python -m pip install "PySide6>=6.11.0"` and `python main.py`.

## Use ShortBoy

1. Select **Add Button** to add an application or website.
2. Assign a category in the add/edit dialog, then use the category sidebar to
   filter the grid.
3. Drag tiles to change their order. Right-click a tile to edit or delete it;
   website tiles also offer an icon refresh action.
4. Open **Settings** to choose a theme or tile size, toggle launcher labels, or
   export/import data.

### Keyboard shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+N` | Add a launcher |
| `Ctrl+,` | Open Settings |
| `Esc` | Close the current dialog |

## Data and privacy

ShortBoy stores launchers, settings, and cached website icons in the current
user's application-data folder. On Windows, the default location is:

```text
%LOCALAPPDATA%\ShortBoy
```

The database is migrated from the previous in-install location on first launch.
Existing legacy `launchers.json` and `config.json` files are imported
automatically when applicable and left in place as recovery copies.
Importing a JSON backup replaces the current launchers and app settings after
confirmation.

Data is local and is not encrypted by ShortBoy. Website favicon retrieval
requires an internet connection; launcher URLs are opened by the default
browser.

## Build for Windows

### Portable folder

Install the project dependencies, then build from the repository root:

```powershell
python -m pip install "PySide6>=6.11.0" "PyInstaller>=6.21.0"
python -m PyInstaller --noconfirm --clean --distpath dist\release --workpath build\release main.spec
```

The executable is created at `dist\release\ShortBoy\ShortBoy.exe`. This is a
one-folder build: keep the accompanying `_internal` directory beside the
executable.

### Inno Setup installer

Install [Inno Setup 6](https://jrsoftware.org/isinfo.php), build the portable
folder using the commands above, then compile the installer:

```powershell
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" .\ShortBoy.iss
```

The installer is written to `dist\installer\ShortBoy-Setup.exe` and installs
per-user under `%LOCALAPPDATA%\Programs\ShortBoy`.

## Run tests

```powershell
python -m unittest discover -s tests -v
```

## Project layout

```text
ShortBoy/
├── main.py              Application entry point
├── app_support.py       Shared theme, settings, and sizing helpers
├── assets/              Application stylesheet
├── dialogs/             Add/edit, category, and settings dialogs
├── logic/               Application and website launch behavior
├── storage/             SQLite persistence and data migration
├── themes/              Theme definitions
├── ui/                  Main window, tray icon, and error dialogs
├── widgets/             Launcher tiles and grid controls
└── tests/               Unit and offscreen UI tests
```

## License

ShortBoy is licensed under the MIT License. See [LICENSE](LICENSE) for details.
