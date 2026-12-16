"""
dialogs/add_button_dialog.py
Add-New-Button dialog — full form with validation and file pickers.
Returns a data dict via result_data(); does NOT save to JSON yet.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

# ─────────────────────────────────────────────────────────────────────────────
_QSS = """
AddButtonDialog {
    background-color: #12121A;
    border: 1px solid #2A2A40;
    border-radius: 12px;
}

/* Header */
#dlgHeader {
    background-color: #16161F;
    border-bottom: 1px solid #222235;
    border-top-left-radius: 12px;
    border-top-right-radius: 12px;
}
#dlgTitle    { font-size: 14px; font-weight: 600; color: #D0D0E8; background: transparent; }
#dlgSubtitle { font-size: 11px; color: #484862; background: transparent; }

/* Field labels */
#fieldLabel {
    font-size: 10px;
    font-weight: 600;
    color: #50506E;
    letter-spacing: 0.8px;
    background: transparent;
}

/* Type toggle pill */
#typeToggle {
    background-color: #0D0D16;
    border: 1px solid #1E1E32;
    border-radius: 9px;
    padding: 3px;
}
#toggleBtn {
    background-color: transparent;
    color: #454568;
    border: none;
    border-radius: 6px;
    padding: 5px 0px;
    font-size: 12px;
    font-weight: 500;
}
#toggleBtn:hover { color: #7878A0; background-color: #181825; }
#toggleBtn[active="true"] {
    background-color: #23234A;
    color: #9EA2F2;
    border: 1px solid #3A3D72;
}

/* Inputs */
QLineEdit {
    background-color: #0D0D16;
    border: 1px solid #1E1E32;
    border-radius: 7px;
    color: #C8C8E0;
    padding: 0 11px;
    font-size: 12px;
    selection-background-color: #3D4196;
}
QLineEdit:focus { border-color: #5E6AD2; background-color: #0F0F1A; }
QLineEdit:hover:!focus { border-color: #2D2D48; }
QLineEdit[error="true"] { border-color: #B05050; background-color: #160E0E; }

/* Browse buttons */
#browseBtn {
    background-color: #181825;
    color: #58588A;
    border: 1px solid #252540;
    border-radius: 7px;
    font-size: 11px;
    padding: 0 10px;
}
#browseBtn:hover  { background-color: #20203A; color: #8888B8; border-color: #333358; }
#browseBtn:pressed { background-color: #101018; }

/* Error */
#errorLabel { font-size: 11px; color: #B86060; padding-left: 2px; }

/* Footer */
#dlgFooter {
    background-color: #16161F;
    border-top: 1px solid #222235;
    border-bottom-left-radius: 12px;
    border-bottom-right-radius: 12px;
}
#btnCancel {
    background-color: #181825;
    color: #68688A;
    border: 1px solid #242438;
    border-radius: 7px;
    padding: 0 20px;
    font-size: 12px;
    font-weight: 500;
}
#btnCancel:hover  { background-color: #202038; color: #9090B8; }
#btnCancel:pressed { background-color: #111120; }
#btnAdd {
    background-color: #383C9A;
    color: #C8CAFF;
    border: 1px solid #5660D0;
    border-radius: 7px;
    padding: 0 20px;
    font-size: 12px;
    font-weight: 600;
}
#btnAdd:hover   { background-color: #464BB8; color: #E0E2FF; }
#btnAdd:pressed { background-color: #2E3280; }
#btnAdd:disabled { background-color: #14141E; color: #303048; border-color: #1C1C2E; }
"""

# ─────────────────────────────────────────────────────────────────────────────


class AddButtonDialog(QDialog):
    """
    Modal dialog for creating or editing a launcher button.

    Usage — Add mode
    ----------------
    dlg = AddButtonDialog(parent=window)
    if dlg.exec() == QDialog.Accepted:
        data = dlg.result_data()   # no "id" key

    Usage — Edit mode
    -----------------
    dlg = AddButtonDialog(parent=window, data=existing_entry)
    if dlg.exec() == QDialog.Accepted:
        data = dlg.result_data()   # includes original "id"
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        data  : dict | None    = None,   # pass to enter edit mode
    ) -> None:
        super().__init__(parent)
        self._edit_mode  = data is not None
        self._edit_data  = dict(data) if data else {}

        self.setObjectName("AddButtonDialog")
        self.setWindowTitle("Edit Button" if self._edit_mode else "Add New Button")
        self.setModal(True)
        self.setFixedSize(460, 476)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setStyleSheet(_QSS)

        self._type: str = "url"
        self._result: dict[str, Any] = {}

        self._build_ui()
        self._connect_signals()

        if self._edit_mode:
            self._prefill(self._edit_data)
        else:
            self._on_type_changed("url")

        self._validate()
        QShortcut(QKeySequence("Escape"), self, activated=self.reject)

    def _prefill(self, data: dict) -> None:
        """Populate all form fields from an existing launcher entry."""
        kind = data.get("type", "url")
        self._on_type_changed(kind)                   # sets toggle + placeholders

        self._inp_title.setText(data.get("label",  ""))
        self._inp_target.setText(data.get("target", ""))
        self._inp_icon.setText(data.get("icon",   ""))

    # ── Public ────────────────────────────────────────────────────────────────

    def result_data(self) -> dict[str, Any]:
        """Return validated form data. Call only after Accepted."""
        return dict(self._result)

    # ── Build ─────────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._make_header())
        root.addWidget(self._make_body(), 1)
        root.addWidget(self._make_footer())

    # ── Header ────────────────────────────────────────────────────────────────

    def _make_header(self) -> QWidget:
        hdr = QFrame()
        hdr.setObjectName("dlgHeader")
        hdr.setFixedHeight(64)
        lay = QVBoxLayout(hdr)
        lay.setContentsMargins(22, 12, 22, 12)
        lay.setSpacing(2)
        title_text    = "Edit Button"    if self._edit_mode else "Add New Button"
        subtitle_text = "Update this launcher's details." if self._edit_mode \
                        else "Add an app shortcut or website to your launcher"
        t = QLabel(title_text);    t.setObjectName("dlgTitle")
        s = QLabel(subtitle_text); s.setObjectName("dlgSubtitle")
        lay.addWidget(t); lay.addWidget(s)
        return hdr

    # ── Body ──────────────────────────────────────────────────────────────────

    def _make_body(self) -> QWidget:
        body = QFrame()
        body.setObjectName("dlgBody")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(22, 16, 22, 8)
        lay.setSpacing(10)

        # Type toggle
        lay.addWidget(self._lbl("TYPE"))
        lay.addWidget(self._make_type_toggle())

        # Title
        lay.addSpacing(2)
        lay.addWidget(self._lbl("TITLE"))
        self._inp_title = self._inp("e.g.  GitHub, VS Code, YouTube …")
        lay.addWidget(self._inp_title)

        # Target
        lay.addSpacing(2)
        self._lbl_target = self._lbl("URL")
        lay.addWidget(self._lbl_target)
        lay.addWidget(self._make_target_row())

        # Icon
        lay.addSpacing(2)
        lay.addWidget(self._lbl("ICON  (optional)"))
        lay.addWidget(self._make_icon_row())

        # Error label
        self._error_lbl = QLabel("")
        self._error_lbl.setObjectName("errorLabel")
        self._error_lbl.setVisible(False)
        lay.addWidget(self._error_lbl)

        lay.addStretch()
        return body

    def _make_type_toggle(self) -> QWidget:
        wrap = QFrame(); wrap.setObjectName("typeToggle")
        lay  = QHBoxLayout(wrap)
        lay.setContentsMargins(3, 3, 3, 3); lay.setSpacing(2)

        self._btn_url = self._toggle_btn("🌐   Website / URL")
        self._btn_app = self._toggle_btn("🖥   Desktop App")

        lay.addWidget(self._btn_url)
        lay.addWidget(self._btn_app)
        return wrap

    def _make_target_row(self) -> QWidget:
        row = QWidget()
        lay = QHBoxLayout(row); lay.setContentsMargins(0,0,0,0); lay.setSpacing(6)
        self._inp_target = self._inp("https://")
        self._inp_target.setFixedHeight(34)
        self._btn_browse_exe = QPushButton("Browse …")
        self._btn_browse_exe.setObjectName("browseBtn")
        self._btn_browse_exe.setFixedSize(80, 34)
        self._btn_browse_exe.setCursor(Qt.PointingHandCursor)
        self._btn_browse_exe.setVisible(False)
        lay.addWidget(self._inp_target, 1)
        lay.addWidget(self._btn_browse_exe)
        return row

    def _make_icon_row(self) -> QWidget:
        row = QWidget()
        lay = QHBoxLayout(row); lay.setContentsMargins(0,0,0,0); lay.setSpacing(6)
        self._inp_icon = self._inp("Leave blank to auto-generate from initials")
        self._inp_icon.setFixedHeight(34)
        btn = QPushButton("Browse …")
        btn.setObjectName("browseBtn"); btn.setFixedSize(80, 34)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(self._pick_icon)
        lay.addWidget(self._inp_icon, 1); lay.addWidget(btn)
        return row

    # ── Footer ────────────────────────────────────────────────────────────────

    def _make_footer(self) -> QWidget:
        ftr = QFrame(); ftr.setObjectName("dlgFooter"); ftr.setFixedHeight(58)
        lay = QHBoxLayout(ftr)
        lay.setContentsMargins(22, 11, 22, 11); lay.setSpacing(8)
        lay.addStretch()

        self._btn_cancel = QPushButton("Cancel")
        self._btn_cancel.setObjectName("btnCancel")
        self._btn_cancel.setFixedHeight(34)
        self._btn_cancel.setCursor(Qt.PointingHandCursor)

        self._btn_add = QPushButton("Save Changes" if self._edit_mode else "Add Button")
        self._btn_add.setObjectName("btnAdd")
        self._btn_add.setFixedHeight(34)
        self._btn_add.setEnabled(False)
        self._btn_add.setCursor(Qt.PointingHandCursor)

        lay.addWidget(self._btn_cancel); lay.addWidget(self._btn_add)
        return ftr

    # ── Small factory helpers ─────────────────────────────────────────────────

    @staticmethod
    def _lbl(text: str) -> QLabel:
        l = QLabel(text); l.setObjectName("fieldLabel"); return l

    @staticmethod
    def _inp(placeholder: str = "") -> QLineEdit:
        w = QLineEdit(); w.setFixedHeight(34); w.setPlaceholderText(placeholder)
        return w

    @staticmethod
    def _toggle_btn(text: str) -> QPushButton:
        b = QPushButton(text); b.setObjectName("toggleBtn")
        b.setFixedHeight(34); b.setCursor(Qt.PointingHandCursor)
        b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        return b

    # ── Signals ───────────────────────────────────────────────────────────────

    def _connect_signals(self) -> None:
        self._btn_url.clicked.connect(lambda: self._on_type_changed("url"))
        self._btn_app.clicked.connect(lambda: self._on_type_changed("app"))
        self._btn_browse_exe.clicked.connect(self._pick_executable)
        self._inp_title.textChanged.connect(self._validate)
        self._inp_target.textChanged.connect(self._validate)
        self._btn_cancel.clicked.connect(self.reject)
        self._btn_add.clicked.connect(self._on_submit)

    # ── Type switching ────────────────────────────────────────────────────────

    def _on_type_changed(self, kind: str) -> None:
        self._type = kind
        is_url = kind == "url"

        for btn, active in ((self._btn_url, is_url), (self._btn_app, not is_url)):
            btn.setProperty("active", "true" if active else "false")
            btn.style().unpolish(btn); btn.style().polish(btn)

        if is_url:
            self._lbl_target.setText("URL")
            self._inp_target.setPlaceholderText("https://example.com")
            self._btn_browse_exe.setVisible(False)
        else:
            self._lbl_target.setText("APP PATH")
            self._inp_target.setPlaceholderText(
                r"C:\Program Files\App\app.exe  or just  notepad"
            )
            self._btn_browse_exe.setVisible(True)

        self._clear_errors()
        self._validate()

    # ── File pickers ──────────────────────────────────────────────────────────

    def _pick_executable(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Application", "",
            "Executables (*.exe *.bat *.cmd *.lnk);;All Files (*.*)"
        )
        if path:
            self._inp_target.setText(path)
            if not self._inp_title.text().strip():
                stem = Path(path).stem.replace("_", " ").replace("-", " ").title()
                self._inp_title.setText(stem)

    def _pick_icon(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Icon", "",
            "Images (*.png *.ico *.jpg *.jpeg *.svg *.bmp);;All Files (*.*)"
        )
        if path:
            self._inp_icon.setText(path)

    # ── Validation ────────────────────────────────────────────────────────────

    def _validate(self) -> None:
        """Live validation — enables Add button when minimum conditions are met."""
        title  = self._inp_title.text().strip()
        target = self._inp_target.text().strip()
        ok = bool(title) and bool(target)
        if ok and self._type == "url":
            ok = target.startswith(("http://", "https://", "www."))
        self._btn_add.setEnabled(ok)
        # Clear red borders while user is typing
        self._set_error(self._inp_title, False)
        self._set_error(self._inp_target, False)
        self._error_lbl.setVisible(False)

    def _full_validate(self) -> str | None:
        """Strict validation on submit. Returns error string or None."""
        title  = self._inp_title.text().strip()
        target = self._inp_target.text().strip()

        if not title:
            self._set_error(self._inp_title, True); self._inp_title.setFocus()
            return "Title is required."

        if not target:
            self._set_error(self._inp_target, True); self._inp_target.setFocus()
            return "Target URL or path is required."

        if self._type == "url":
            if not target.startswith(("http://", "https://")):
                if target.startswith("www."):
                    self._inp_target.setText("https://" + target)
                else:
                    self._set_error(self._inp_target, True)
                    return "URL must start with  http://  or  https://"

        return None

    @staticmethod
    def _set_error(widget: QLineEdit, err: bool) -> None:
        widget.setProperty("error", "true" if err else "false")
        widget.style().unpolish(widget); widget.style().polish(widget)

    def _clear_errors(self) -> None:
        self._set_error(self._inp_title, False)
        self._set_error(self._inp_target, False)
        self._error_lbl.setVisible(False)

    # ── Submit ────────────────────────────────────────────────────────────────

    def _on_submit(self) -> None:
        err = self._full_validate()
        if err:
            self._error_lbl.setText(f"⚠  {err}")
            self._error_lbl.setVisible(True)
            return

        self._result = {
            "label":  self._inp_title.text().strip(),
            "target": self._inp_target.text().strip(),
            "type":   self._type,
            "icon":   self._inp_icon.text().strip(),
        }
        # Preserve id so update_launcher() can find the right entry
        if self._edit_mode and "id" in self._edit_data:
            self._result["id"] = self._edit_data["id"]
        self.accept()