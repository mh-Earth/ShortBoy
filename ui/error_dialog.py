"""Standard platform-styled error dialogs."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox, QWidget


def show_error_dialog(
    parent: QWidget,
    title: str,
    detail: str = "",
) -> QMessageBox:
    dialog = QMessageBox(
        QMessageBox.Icon.Critical,
        title,
        detail,
        QMessageBox.StandardButton.Ok,
        parent,
    )
    dialog.setOption(QMessageBox.Option.DontUseNativeDialog, False)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

    dialogs = getattr(parent, "_shortboy_error_dialogs", None)
    if dialogs is None:
        dialogs = []
        setattr(parent, "_shortboy_error_dialogs", dialogs)
    dialogs.append(dialog)
    dialog.finished.connect(lambda _result: dialogs.remove(dialog))
    dialog.open()
    return dialog
