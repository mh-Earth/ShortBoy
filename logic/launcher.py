"""
logic/launcher.py

Execution engine for launcher buttons.
Pure logic — no UI imports, fully testable in isolation.

Supports
--------
- URL   → default system browser via webbrowser.open()
- App   → os.startfile() for file paths; subprocess for bare commands
          Expands environment variables (%APPDATA%, $HOME, etc.)
          Resolves bare command names via PATH (e.g. "code", "notepad")
"""
from __future__ import annotations

import logging
import os
import platform
import shutil
import subprocess
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

# Extensions that should use os.startfile on Windows
_STARTFILE_EXTS = {".exe", ".lnk", ".bat", ".cmd", ".msi", ".ps1", ".vbs"}

# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class LaunchResult:
    """
    Returned by every launch call.

    Attributes
    ----------
    success : True if the process / browser was started without error
    message : Short human-readable summary (suitable for status bar)
    detail  : Longer technical detail (suitable for an error dialog body)
    """
    success: bool
    message: str
    detail : str = field(default="")

    # Convenience constructors
    @classmethod
    def ok(cls, message: str) -> "LaunchResult":
        return cls(success=True, message=message)

    @classmethod
    def fail(cls, message: str, detail: str = "") -> "LaunchResult":
        return cls(success=False, message=message, detail=detail)


# ── Public entry point ────────────────────────────────────────────────────────

def launch(data: dict[str, Any]) -> LaunchResult:
    """
    Dispatch to the correct launcher based on data["type"].

    Parameters
    ----------
    data : launcher dict with at minimum {"label", "target", "type"}

    Returns
    -------
    LaunchResult
    """
    kind   = data.get("type", "url")
    target = (data.get("target") or "").strip()
    label  = (data.get("label")  or "?").strip()

    if not target:
        return LaunchResult.fail(
            f"Cannot launch '{label}' — target is empty.",
            "The launcher entry has no target URL or file path."
        )

    if kind == "url":
        return _launch_url(target, label)
    elif kind == "app":
        return _launch_app(target, label)
    else:
        return LaunchResult.fail(
            f"Unknown launcher type '{kind}'.",
            f"Expected 'url' or 'app', got '{kind}'."
        )


# ── URL launcher ──────────────────────────────────────────────────────────────

def _launch_url(url: str, label: str) -> LaunchResult:
    """Open *url* in the system default browser."""
    # Auto-fix bare domains typed without a scheme
    if not url.startswith(("http://", "https://", "ftp://",
                            "mailto:", "file:///")):
        if url.startswith("www."):
            url = "https://" + url
        else:
            return LaunchResult.fail(
                f"Invalid URL for '{label}'.",
                f"'{url}' is not a valid URL.\n"
                "URLs must start with  http://  or  https://"
            )

    try:
        opened = webbrowser.open(url, new=2, autoraise=True)
        if opened:
            log.info("URL opened: %s", url)
            return LaunchResult.ok(f"Opened '{label}' in browser.")
        else:
            # webbrowser.open returns False when no browser is found
            return LaunchResult.fail(
                f"Could not open '{label}' — no default browser found.",
                f"webbrowser.open() returned False for:\n{url}"
            )
    except Exception as exc:
        log.exception("URL launch failed: %s", url)
        return LaunchResult.fail(
            f"Failed to open '{label}'.",
            str(exc)
        )


# ── App launcher ──────────────────────────────────────────────────────────────

def _launch_app(path: str, label: str) -> LaunchResult:
    """
    Launch a desktop application.

    Strategy (Windows-first, with Linux/macOS fallback):
    1. Expand environment variables (%APPDATA%, $HOME, …)
    2. If it's a bare command name (no path sep, no extension),
       resolve via PATH with shutil.which().
    3. On Windows:  os.startfile() for recognised extensions; otherwise Popen.
    4. On other OS: subprocess.Popen([resolved_path]).
    """
    expanded = _expand_path(path)
    resolved = _resolve_path(expanded)

    if resolved is None:
        return LaunchResult.fail(
            f"Cannot find '{label}' — file not found.",
            f"No file or command found at:\n{path}\n\n"
            "Check that the path is correct and the application is installed."
        )

    log.info("Launching app: %s → %s", path, resolved)

    system = platform.system()
    try:
        if system == "Windows":
            return _windows_launch(resolved, label)
        else:
            return _posix_launch(resolved, label)

    except PermissionError:
        return LaunchResult.fail(
            f"Permission denied launching '{label}'.",
            f"The current user does not have permission to run:\n{resolved}"
        )
    except FileNotFoundError:
        return LaunchResult.fail(
            f"File not found for '{label}'.",
            f"The file was not found at launch time:\n{resolved}"
        )
    except OSError as exc:
        log.exception("App launch OSError: %s", resolved)
        return LaunchResult.fail(
            f"OS error launching '{label}'.",
            str(exc)
        )
    except Exception as exc:
        log.exception("App launch unexpected error: %s", resolved)
        return LaunchResult.fail(
            f"Unexpected error launching '{label}'.",
            str(exc)
        )


def _windows_launch(path: str, label: str) -> LaunchResult:
    """Windows-specific launch using os.startfile where possible."""
    ext = Path(path).suffix.lower()

    if ext in _STARTFILE_EXTS or Path(path).is_file():
        # os.startfile honours file associations (icons, UAC, etc.)
        os.startfile(path)                       # type: ignore[attr-defined]
    else:
        # Bare command or unknown extension — fall back to Popen
        subprocess.Popen(
            path,
            shell=False,
            creationflags=subprocess.DETACHED_PROCESS
                          | subprocess.CREATE_NEW_PROCESS_GROUP,
        )

    return LaunchResult.ok(f"Launched '{label}'.")


def _posix_launch(path: str, label: str) -> LaunchResult:
    """macOS / Linux launch via subprocess."""
    system = platform.system()
    if system == "Darwin":
        subprocess.Popen(["open", path])
    else:
        # Linux — try xdg-open first, fall back to direct execution
        if shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", path])
        else:
            subprocess.Popen([path])

    return LaunchResult.ok(f"Launched '{label}'.")


# ── Path helpers ──────────────────────────────────────────────────────────────

def _expand_path(path: str) -> str:
    """Expand %WINVAR% and $UNIXVAR% style variables, then ~ home dir."""
    return os.path.expanduser(os.path.expandvars(path))


def _resolve_path(path: str) -> str | None:
    """
    Return a usable path string, or None if the target cannot be found.

    - Absolute/relative file paths: check existence.
    - Bare command names:           search PATH with shutil.which().
    """
    p = Path(path)

    # Already an absolute path or relative path with separators
    if p.is_absolute() or (os.sep in path) or ("/" in path):
        return path if p.exists() else None

    # Bare command (e.g. "notepad", "code", "chrome")
    found = shutil.which(path)
    if found:
        return found

    # Last resort: return as-is and let the OS deal with it
    # (handles Windows built-ins like "calc", "mspaint")
    if platform.system() == "Windows":
        return path

    return None