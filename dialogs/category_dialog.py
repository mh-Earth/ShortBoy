"""Dialog for adding, renaming, and removing launcher categories."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class CategoryDialog(QDialog):
    """Edit category names and return ordered names plus record migrations."""

    def __init__(
        self,
        categories: list[str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("CategoryDialog")
        self.setWindowTitle("Manage Categories")
        self.setFixedSize(430, 480)
        self._categories = list(categories)
        self._changes: list[tuple[str, str]] = []

        self._apply_style()

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)

        title = QLabel("Manage Categories")
        title.setObjectName("categoryDialogTitle")
        subtitle = QLabel(
            "Organize launchers into groups. Uncategorized is always available."
        )
        subtitle.setObjectName("categoryDialogSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        self._list = QListWidget()
        self._list.setObjectName("categoryList")
        self._list.addItems(self._categories)
        root.addWidget(self._list, 1)
        if self._categories:
            self._list.setCurrentRow(0)

        actions = QHBoxLayout()
        actions.setSpacing(12)
        self._add = QPushButton("Add")
        self._rename = QPushButton("Rename")
        self._remove = QPushButton("Remove")
        for button, object_name in (
            (self._add, "categoryAddButton"),
            (self._rename, "categoryRenameButton"),
            (self._remove, "categoryRemoveButton"),
        ):
            button.setObjectName(object_name)
            button.setMinimumHeight(38)
            button.setCursor(Qt.PointingHandCursor)
            actions.addWidget(button)
        root.addLayout(actions)

        footer = QHBoxLayout()
        footer.addStretch()
        done = QPushButton("Done")
        done.setObjectName("categoryDoneButton")
        done.setMinimumSize(94, 36)
        done.setCursor(Qt.PointingHandCursor)
        done.setDefault(True)
        footer.addWidget(done)
        root.addLayout(footer)

        self._add.clicked.connect(self._add_category)
        self._rename.clicked.connect(self._rename_category)
        self._remove.clicked.connect(self._remove_category)
        done.clicked.connect(self.accept)
        self._list.itemDoubleClicked.connect(lambda _item: self._rename_category())

    def _apply_style(self) -> None:
        from app_support import get_theme_manager
        theme = get_theme_manager()
        background = theme.get_var(
            "canvas-background",
            theme.get_var("canvas-bg", "#0F0F18"),
        )
        card = theme.get_var("card-bg", "#12121A")
        border = theme.get_var("button-border", "#2A2A40")
        text = theme.get_var("text-primary", "#D0D0E8")
        secondary = theme.get_var("text-secondary", "#9898B2")
        muted = theme.get_var("text-muted", "#525268")
        hover = theme.get_var("button-bg-hover", "#222238")
        accent = theme.get_var("accent", "#5E6AD2")
        accent_hover = theme.get_var("accent-hover", "#7480E8")
        accent_dim = theme.get_var("accent-dim", "#23264A")
        self.setStyleSheet(f"""
            QDialog#CategoryDialog {{
                background: {background};
                border: 1px solid {border};
                border-radius: 12px;
            }}
            QLabel#categoryDialogTitle {{
                color: {text};
                font-size: 15px;
                font-weight: 600;
            }}
            QLabel#categoryDialogSubtitle {{
                color: {muted};
                font-size: 11px;
                padding-bottom: 4px;
            }}
            QListWidget#categoryList {{
                background-color: {card};
                color: {secondary};
                border: 1px solid {border};
                border-radius: 8px;
                padding: 5px;
                outline: none;
            }}
            QListWidget#categoryList::item {{
                min-height: 30px;
                padding: 4px 9px;
                border-radius: 5px;
            }}
            QListWidget#categoryList::item:selected {{
                background-color: {accent_dim};
                color: {text};
            }}
            QPushButton#categoryAddButton,
            QPushButton#categoryRenameButton,
            QPushButton#categoryRemoveButton {{
                background-color: {card};
                color: {secondary};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 5px 12px;
            }}
            QPushButton#categoryAddButton:hover,
            QPushButton#categoryRenameButton:hover,
            QPushButton#categoryRemoveButton:hover {{
                background-color: {hover};
                color: {text};
            }}
            QPushButton#categoryRemoveButton:hover {{
                color: #F08080;
            }}
            QPushButton#categoryDoneButton {{
                background-color: {accent};
                color: {text};
                border: none;
                border-radius: 6px;
                font-weight: 600;
            }}
            QPushButton#categoryDoneButton:hover {{
                background-color: {accent_hover};
            }}
        """)

    def result_data(self) -> tuple[list[str], list[tuple[str, str]]]:
        return list(self._categories), list(self._changes)

    def _add_category(self) -> None:
        name, accepted = QInputDialog.getText(self, "Add Category", "Category name:")
        if not accepted:
            return
        name = name.strip()
        if not self._valid_new_name(name):
            return
        self._categories.append(name)
        self._list.addItem(name)
        self._list.setCurrentRow(len(self._categories) - 1)

    def _rename_category(self) -> None:
        current = self._selected_category()
        if current is None:
            return
        if current.casefold() == "uncategorized":
            QMessageBox.information(
                self, "Cannot Rename", "Uncategorized is the fallback category and cannot be renamed."
            )
            return

        name, accepted = QInputDialog.getText(
            self, "Rename Category", "New category name:", text=current
        )
        if not accepted:
            return
        name = name.strip()
        if not self._valid_new_name(name, excluding=current):
            return

        index = self._categories.index(current)
        self._categories[index] = name
        self._changes.append((current, name))
        self._list.item(index).setText(name)

    def _remove_category(self) -> None:
        current = self._selected_category()
        if current is None:
            return
        if current.casefold() == "uncategorized":
            QMessageBox.information(
                self, "Cannot Remove", "Uncategorized is required as the fallback category."
            )
            return

        answer = QMessageBox.question(
            self,
            "Remove Category",
            f"Remove '{current}'? Its launchers will move to Uncategorized.",
            QMessageBox.Yes | QMessageBox.Cancel,
            QMessageBox.Cancel,
        )
        if answer != QMessageBox.Yes:
            return

        index = self._categories.index(current)
        self._categories.pop(index)
        self._changes.append((current, "Uncategorized"))
        self._list.takeItem(index)
        if self._categories:
            self._list.setCurrentRow(min(index, len(self._categories) - 1))

    def _selected_category(self) -> str | None:
        item = self._list.currentItem()
        return item.text() if item else None

    def _valid_new_name(self, name: str, excluding: str | None = None) -> bool:
        if not name:
            QMessageBox.information(self, "Invalid Name", "Category name cannot be empty.")
            return False
        if name.casefold() == "all":
            QMessageBox.information(self, "Reserved Name", "'All' is reserved for the category filter.")
            return False
        if any(
            category.casefold() == name.casefold() and category != excluding
            for category in self._categories
        ):
            QMessageBox.information(self, "Duplicate Category", "A category with that name already exists.")
            return False
        return True
