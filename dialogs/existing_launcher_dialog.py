"""Searchable picker for moving an existing launcher into a category."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from PySide6.QtCore import QItemSelectionModel, QSize, Qt
from PySide6.QtGui import QKeySequence, QPainter, QPainterPath, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app_support import get_theme_manager
from dialogs.window_drag import enable_window_drag


_QSS = """
QDialog#ExistingLauncherDialog {
    background: {{canvas-background}};
    border: 1px solid {{button-border}};
    border-radius: 12px;
}
#pickerTitle {
    background: transparent;
    color: {{text-primary}};
    font-size: 16px;
    font-weight: 600;
}
#pickerSubtitle {
    background: transparent;
    color: {{text-secondary}};
    font-size: 11px;
}
#pickerSearch {
    background: {{input-bg}};
    color: {{text-primary}};
    border: 1px solid {{input-border}};
    border-radius: 7px;
    padding: 0 11px;
    font-size: 12px;
}
#pickerSearch:focus { border-color: {{input-border-focus}}; }
#launcherList {
    background: {{card-bg}};
    border: 1px solid {{button-border}};
    border-radius: 8px;
    padding: 5px;
    outline: none;
}
#launcherList::item {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    min-height: 60px;
    padding: 4px;
}
#launcherList::item:selected {
    background: {{accent-dim}};
    border-color: {{accent}};
}
#launcherRow,
#launcherName,
#launcherDetails,
#emptyMessage,
#pickerHint { background: transparent; }
#launcherAvatar {
    background: {{accent-dim}};
    color: {{accent}};
    border-radius: 19px;
    font-size: 12px;
    font-weight: 600;
}
#launcherName { color: {{text-primary}}; font-size: 12px; font-weight: 600; }
#launcherDetails { color: {{text-secondary}}; font-size: 10px; }
#emptyMessage { color: {{text-secondary}}; font-size: 12px; }
#pickerHint { color: {{text-secondary}}; font-size: 10px; }
#pickerFooter {
    background: {{toolbar-bg}};
    border-top: 1px solid {{toolbar-border}};
}
#pickerCancel {
    background: {{button-bg}};
    color: {{text-secondary}};
    border: 1px solid {{button-border}};
    border-radius: 7px;
    padding: 0 16px;
    font-size: 12px;
}
#pickerCancel:hover { background: {{button-bg-hover}}; color: {{text-primary}}; }
#pickerMove {
    background: {{accent}};
    color: {{accent-text}};
    border: 1px solid {{accent}};
    border-radius: 7px;
    padding: 0 16px;
    font-size: 12px;
    font-weight: 600;
}
#pickerMove:hover { background: {{accent}}; }
#pickerMove:disabled { background: {{button-bg}}; color: {{text-muted}}; border-color: {{button-border}}; }
"""


class ExistingLauncherDialog(QDialog):
    """Choose launchers to move, adding search for larger collections."""

    SEARCH_THRESHOLD = 8

    def __init__(
        self,
        launchers: list[dict[str, Any]],
        target_category: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._launchers = list(launchers)
        self._target_category = target_category
        self._row_content: list[tuple[QListWidgetItem, QLabel, QLabel]] = []
        self.setObjectName("ExistingLauncherDialog")
        self.setWindowTitle("Add Existing Launcher")
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setModal(True)
        self.resize(560, 540)
        self.setMinimumSize(460, 400)
        self.setStyleSheet(get_theme_manager().render_stylesheet(_QSS))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QFrame()
        self._window_drag = enable_window_drag(self, header)
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(22, 18, 22, 12)
        header_layout.setSpacing(5)
        title = QLabel("Add Existing Launcher")
        title.setObjectName("pickerTitle")
        subtitle = QLabel(
            f"Choose one or more launchers to move into {target_category}."
        )
        subtitle.setObjectName("pickerSubtitle")
        header_layout.addWidget(title)
        header_layout.addWidget(subtitle)
        root.addWidget(header)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(22, 10, 22, 16)
        body_layout.setSpacing(10)

        self._search = QLineEdit()
        self._search.setObjectName("pickerSearch")
        self._search.setFixedHeight(36)
        self._search.setPlaceholderText("Search by name, category, or location")
        self._search.setClearButtonEnabled(True)
        self._search.setVisible(len(self._launchers) >= self.SEARCH_THRESHOLD)
        body_layout.addWidget(self._search)

        self._list = QListWidget()
        self._list.setObjectName("launcherList")
        self._list.setSelectionMode(QListWidget.ExtendedSelection)
        self._list.setSpacing(4)
        body_layout.addWidget(self._list, 1)

        self._empty = QLabel("No launchers match your search.")
        self._empty.setObjectName("emptyMessage")
        self._empty.setAlignment(Qt.AlignCenter)
        self._empty.hide()
        body_layout.addWidget(self._empty, 1)
        root.addWidget(body, 1)

        footer = QFrame()
        footer.setObjectName("pickerFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(22, 12, 22, 12)
        footer_layout.setSpacing(8)
        hint = QLabel("Ctrl/Shift-click to select multiple")
        hint.setObjectName("pickerHint")
        footer_layout.addWidget(hint)
        footer_layout.addStretch()
        self._cancel = QPushButton("Cancel")
        self._cancel.setObjectName("pickerCancel")
        self._cancel.setFixedHeight(36)
        self._cancel.setCursor(Qt.PointingHandCursor)
        self._move = QPushButton(f"Move to {target_category}")
        self._move.setObjectName("pickerMove")
        self._move.setFixedHeight(36)
        self._move.setCursor(Qt.PointingHandCursor)
        self._move.setEnabled(False)
        footer_layout.addWidget(self._cancel)
        footer_layout.addWidget(self._move)
        root.addWidget(footer)

        self._populate_list()
        self._search.textChanged.connect(self._filter_launchers)
        self._list.itemSelectionChanged.connect(self._update_selection)
        self._list.itemActivated.connect(lambda _item: self._accept_selection())
        self._cancel.clicked.connect(self.reject)
        self._move.clicked.connect(self._accept_selection)
        QShortcut(QKeySequence("Escape"), self, activated=self.reject)
        QShortcut(QKeySequence("Return"), self, activated=self._accept_selection)

    def selected_launchers(self) -> list[dict[str, Any]]:
        return [
            dict(self._launchers[item.data(Qt.UserRole)])
            for item in self._list.selectedItems()
        ]

    def _populate_list(self) -> None:
        for index, launcher in enumerate(self._launchers):
            label = str(launcher.get("label") or "Untitled")
            category = str(launcher.get("category") or "Uncategorized")
            target = str(launcher.get("target") or "")
            item = QListWidgetItem()
            item.setData(Qt.UserRole, index)
            item.setToolTip(f"{label}\n{category}\n{target}")
            self._list.addItem(item)

            row = QWidget()
            row.setObjectName("launcherRow")
            row.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(8, 4, 8, 4)
            row_layout.setSpacing(11)
            avatar = QLabel(self._initials(label))
            avatar.setObjectName("launcherAvatar")
            avatar.setAlignment(Qt.AlignCenter)
            avatar.setFixedSize(38, 38)
            icon = self._load_launcher_icon(
                str(launcher.get("icon") or ""),
                avatar.width(),
                avatar.devicePixelRatioF(),
            )
            if icon is not None:
                avatar.setText("")
                avatar.setPixmap(icon)

            text = QVBoxLayout()
            text.setContentsMargins(0, 0, 0, 0)
            text.setSpacing(3)
            name = QLabel(label)
            name.setObjectName("launcherName")
            name.setWordWrap(True)
            details = QLabel(
                f"{category}  ·  {self._add_wrap_opportunities(target)}"
            )
            details.setObjectName("launcherDetails")
            details.setWordWrap(True)
            details.setToolTip(target)
            text.addWidget(name)
            text.addWidget(details)
            row_layout.addWidget(avatar)
            row_layout.addLayout(text, 1)
            row.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            item.setSizeHint(QSize(0, 68))
            self._list.setItemWidget(item, row)
            self._row_content.append((item, name, details))

        if self._launchers:
            self._list.setCurrentRow(0)
        else:
            self._list.hide()
            self._empty.setText("There are no launchers in other categories.")
            self._empty.show()
        self._update_row_heights()
        self._update_selection()

    def _filter_launchers(self, query: str) -> None:
        normalized = query.strip().casefold()
        first_visible: QListWidgetItem | None = None
        for index in range(self._list.count()):
            item = self._list.item(index)
            launcher = self._launchers[item.data(Qt.UserRole)]
            searchable = " ".join(
                str(launcher.get(key) or "")
                for key in ("label", "category", "target", "type")
            ).casefold()
            item.setHidden(bool(normalized) and normalized not in searchable)
            if not item.isHidden() and first_visible is None:
                first_visible = item

        current = self._list.currentItem()
        if current is None or current.isHidden():
            self._list.setCurrentItem(
                first_visible,
                QItemSelectionModel.NoUpdate,
            )
        has_results = first_visible is not None
        self._list.setVisible(has_results)
        self._empty.setVisible(not has_results)
        self._empty.setText("No launchers match your search.")
        self._update_selection()

    def _update_selection(self, *_args) -> None:
        count = len(self._list.selectedItems())
        self._move.setEnabled(count > 0)
        self._move.setText(f"Move {count} to {self._target_category}")

    def _accept_selection(self) -> None:
        if self.selected_launchers():
            self.accept()

    def _update_row_heights(self) -> None:
        text_width = max(120, self._list.viewport().width() - 76)
        for item, name, details in self._row_content:
            name_lines = max(
                1,
                math.ceil(
                    name.fontMetrics().horizontalAdvance(name.text()) / text_width
                ),
            )
            detail_lines = max(
                1,
                math.ceil(
                    details.fontMetrics().horizontalAdvance(details.text())
                    / text_width
                ),
            )
            text_height = (
                name_lines * name.fontMetrics().height()
                + detail_lines * details.fontMetrics().height()
                + 3
            )
            item.setSizeHint(QSize(0, max(68, text_height + 12)))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_row_content") and hasattr(self, "_list"):
            self._update_row_heights()

    @staticmethod
    def _initials(label: str) -> str:
        words = label.split()
        if len(words) > 1:
            return (words[0][0] + words[1][0]).upper()
        return label[:2].upper()

    @staticmethod
    def _add_wrap_opportunities(value: str) -> str:
        for delimiter in ("/", "\\", ".", "-", "_", "?", "&"):
            value = value.replace(delimiter, delimiter + "\u200b")
        return value

    @staticmethod
    def _load_launcher_icon(
        icon_path: str,
        logical_size: int,
        device_pixel_ratio: float,
    ) -> QPixmap | None:
        if not icon_path or not Path(icon_path).is_file():
            return None

        source = QPixmap(icon_path)
        if source.isNull():
            return None

        pixel_size = max(1, round(logical_size * device_pixel_ratio))
        scaled = source.scaled(
            pixel_size,
            pixel_size,
            Qt.KeepAspectRatioByExpanding,
            Qt.SmoothTransformation,
        )
        result = QPixmap(pixel_size, pixel_size)
        result.fill(Qt.transparent)
        painter = QPainter(result)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addEllipse(0, 0, pixel_size, pixel_size)
        painter.setClipPath(clip)
        painter.drawPixmap(
            (pixel_size - scaled.width()) // 2,
            (pixel_size - scaled.height()) // 2,
            scaled,
        )
        painter.end()
        result.setDevicePixelRatio(device_pixel_ratio)
        return result
