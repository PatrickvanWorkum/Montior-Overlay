"""Drag-to-reorder bar layout with per-metric colour, font and new-line."""

from __future__ import annotations

from copy import deepcopy

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QColorDialog,
    QDialog,
    QFontComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionButton,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)


_TEMP_ROLE = Qt.UserRole + 1
_TEMP_WIDTH = 124
_TEMP_ON_ROW = {
    "cpu": ("cpu_temp", "CPU TEMP", "#FF8C66"),
    "gpu": ("gpu_temp", "GPU TEMP", "#66E0A3"),
}


def _temp_strip(rect: QRect) -> QRect:
    return QRect(rect.right() - _TEMP_WIDTH + 1, rect.top(), _TEMP_WIDTH, rect.height())


class _List(QListWidget):
    reordered = Signal()

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().dropEvent(event)
        self.reordered.emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt naming
        item = self.itemAt(event.position().toPoint())
        if item is not None and self._hits_temp(item, event.position().toPoint()):
            editor = self.parent()
            if isinstance(editor, LayoutEditor):
                editor._toggle_temp(item)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 - Qt naming
        item = self.itemAt(event.position().toPoint())
        if item is not None and self._hits_temp(item, event.position().toPoint()):
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def _hits_temp(self, item: QListWidgetItem, pos) -> bool:
        extra = item.data(_TEMP_ROLE)
        if not isinstance(extra, dict):
            return False
        return _temp_strip(self.visualItemRect(item)).contains(pos)


class _RowDelegate(QStyledItemDelegate):
    """Paint each row in its own colour, selected or not.

    A stylesheet on the list replaces the item foreground with white whenever
    the row is not selected, so the colour vanished until the next click.
    """

    def paint(self, painter, option, index) -> None:  # noqa: N802 - Qt naming
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        color = index.data(Qt.ForegroundRole)
        if hasattr(color, "color"):
            color = color.color()
        if not isinstance(color, QColor) or not color.isValid():
            color = QColor("#ffffff")
        text = opt.text
        widget = opt.widget
        style = widget.style() if widget is not None else QApplication.style()
        rect = style.subElementRect(QStyle.SE_ItemViewItemText, opt, widget)
        extra = index.data(_TEMP_ROLE)
        if isinstance(extra, dict):
            rect.setRight(min(rect.right(), opt.rect.right() - _TEMP_WIDTH))
        opt.text = ""
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, widget)
        painter.save()
        painter.setPen(color)
        painter.setFont(opt.font)
        shown = QFontMetrics(opt.font).elidedText(text, Qt.ElideRight, max(0, rect.width()))
        painter.drawText(rect, int(Qt.AlignVCenter | Qt.AlignLeft), shown)
        if isinstance(extra, dict):
            self._paint_temp(painter, style, widget, opt, extra)
        painter.restore()

    def _paint_temp(self, painter, style, widget, option, extra: dict) -> None:
        enabled = bool(extra.get("enabled"))
        color = QColor(extra.get("color") or "#ffffff")
        if not enabled:
            color = QColor((color.red() + 90) // 2, (color.green() + 90) // 2, (color.blue() + 90) // 2)
        strip = _temp_strip(option.rect).adjusted(6, 0, -8, 0)
        box = QStyleOptionButton()
        box.state = QStyle.State_Enabled | (QStyle.State_On if enabled else QStyle.State_Off)
        box.rect = QRect(strip.left(), strip.center().y() - 8, 16, 16)
        style.drawPrimitive(QStyle.PE_IndicatorCheckBox, box, painter, widget)
        painter.setPen(color)
        label = QRect(box.rect.right() + 6, strip.top(), strip.width() - 22, strip.height())
        painter.drawText(label, int(Qt.AlignVCenter | Qt.AlignLeft), str(extra.get("label") or ""))

from ..layout import default_layout, normalize_layout
from . import theme
from .widgets import SpinBox


class BlockEditor(QDialog):
    def __init__(self, block: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{block['label']} appearance")
        self.setObjectName("page")
        self.setStyleSheet(theme.CONTROL_QSS)
        self.setModal(True)
        self.resize(380, 260)
        self._block = deepcopy(block)
        self._color = QColor(block.get("color", "#ffffff"))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(10)

        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("Label colour"))
        self._swatch = QPushButton()
        self._swatch.setFixedSize(88, 28)
        self._paint_swatch()
        self._swatch.clicked.connect(self._pick_color)
        color_row.addStretch(1)
        color_row.addWidget(self._swatch)
        layout.addLayout(color_row)

        font_row = QHBoxLayout()
        font_row.addWidget(QLabel("Font"))
        self._font = QFontComboBox()
        self._font.setCurrentFont(QFont(block.get("font_family") or "Segoe UI"))
        font_row.addWidget(self._font, 1)
        layout.addLayout(font_row)

        size_row = QHBoxLayout()
        size_row.addWidget(QLabel("Font size"))
        self._size = SpinBox()
        self._size.setRange(8, 48)
        self._size.setSuffix(" px")
        self._size.setValue(int(block.get("font_size") or 13))
        size_row.addStretch(1)
        size_row.addWidget(self._size)
        layout.addLayout(size_row)

        self._newline = QCheckBox("Start this metric on a new line")
        self._newline.setChecked(bool(block.get("new_line")))
        layout.addWidget(self._newline)
        layout.addStretch(1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save")
        save.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def _paint_swatch(self) -> None:
        self._swatch.setStyleSheet(
            f"background: {self._color.name()}; border-radius: 3px; border: 1px solid {theme.BORDER};"
        )

    def _pick_color(self) -> None:
        chosen = QColorDialog.getColor(self._color, self, "Label colour")
        if chosen.isValid():
            self._color = chosen
            self._paint_swatch()

    def result_block(self) -> dict:
        block = deepcopy(self._block)
        block["color"] = self._color.name()
        block["font_family"] = self._font.currentFont().family()
        block["font_size"] = int(self._size.value())
        block["new_line"] = self._newline.isChecked()
        return block


class LayoutEditor(QWidget):
    """The live list of every metric block, in draw order."""

    changed = Signal(list)
    extras_changed = Signal(str, bool)

    def __init__(self, blocks: list[dict] | None = None) -> None:
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(9)

        self._list = _List()
        self._list.setDragDropMode(QAbstractItemView.InternalMove)
        self._list.setDefaultDropAction(Qt.MoveAction)
        self._list.setSelectionMode(QAbstractItemView.SingleSelection)
        self._list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._list.setStyleSheet(
            f"QListWidget {{ background: {theme.WINDOW_BG}; border: none; }}"
            f"QListWidget::item {{ background: {theme.ROW_BG}; margin-bottom: 2px; "
            f"padding: 3px 10px; border-radius: 3px; }}"
            f"QListWidget::item:selected {{ background: {theme.CONTROL_BG}; }}"
        )
        self._list.setItemDelegate(_RowDelegate(self._list))
        self._list.itemDoubleClicked.connect(self._edit_item)
        self._list.itemChanged.connect(self._on_item_changed)
        self._list.reordered.connect(self._emit)
        self._list.itemSelectionChanged.connect(self._list.viewport().update)
        self._updating = False
        self._extras = {"cpu_temp": True, "gpu_temp": False}

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        title = QLabel("Bar layout")
        title.setObjectName("sectionTitle")
        edit = QPushButton("Edit selected")
        edit.clicked.connect(self._edit_selected)
        reset = QPushButton("Reset order and appearance")
        reset.clicked.connect(self.reset_defaults)
        header.addWidget(title, 0, Qt.AlignVCenter)
        header.addWidget(edit, 0, Qt.AlignVCenter)
        header.addWidget(reset, 0, Qt.AlignVCenter)
        header.addStretch(1)
        outer.addLayout(header)
        outer.addWidget(self._list)

        self.set_blocks(blocks or default_layout())

    def set_blocks(self, blocks: list[dict]) -> None:
        self._list.blockSignals(True)
        self._list.clear()
        for block in normalize_layout(blocks):
            self._list.addItem(self._make_item(block))
        self._list.blockSignals(False)
        self._fit_height()

    def set_extras(self, cpu_temp: bool, gpu_temp: bool) -> None:
        """Sync the temperature ticks without writing settings back."""
        self._extras = {"cpu_temp": bool(cpu_temp), "gpu_temp": bool(gpu_temp)}
        for index in range(self._list.count()):
            self._stamp_temp(self._list.item(index))
        self._list.viewport().update()

    def _fit_height(self) -> None:
        count = self._list.count()
        height = self._list.frameWidth() * 2
        for row in range(count):
            hint = self._list.sizeHintForRow(row)
            height += hint if hint > 0 else 26
        self._list.setFixedHeight(height + count * 2 + 4)

    def _make_item(self, block: dict) -> QListWidgetItem:
        extra = "  ·  new line" if block.get("new_line") else ""
        text = (
            f"{block['label']}    {block.get('font_family') or 'Segoe UI'}  "
            f"{int(block.get('font_size') or 13)}px{extra}"
        )
        item = QListWidgetItem(text)
        item.setFlags(
            Qt.ItemIsEnabled
            | Qt.ItemIsSelectable
            | Qt.ItemIsDragEnabled
            | Qt.ItemIsDropEnabled
            | Qt.ItemIsUserCheckable
        )
        item.setData(Qt.UserRole, deepcopy(block))
        item.setCheckState(Qt.Checked if block.get("enabled", True) else Qt.Unchecked)
        item.setForeground(self._row_color(block))
        item.setToolTip("Tick to show this reading. Drag to reorder. Double-click to edit.")
        self._stamp_temp(item)
        return item

    def _stamp_temp(self, item: QListWidgetItem) -> None:
        block = item.data(Qt.UserRole) or {}
        spec = _TEMP_ON_ROW.get(block.get("id"))
        if spec is None:
            item.setData(_TEMP_ROLE, None)
            return
        metric_id, label, color = spec
        item.setData(
            _TEMP_ROLE,
            {
                "id": metric_id,
                "label": label,
                "color": color,
                "enabled": bool(self._extras.get(metric_id)),
            },
        )

    def _toggle_temp(self, item: QListWidgetItem) -> None:
        extra = item.data(_TEMP_ROLE) or {}
        metric_id = extra.get("id")
        if metric_id not in self._extras:
            return
        enabled = not self._extras[metric_id]
        self._extras[metric_id] = enabled
        self._stamp_temp(item)
        self._list.viewport().update()
        self.extras_changed.emit(metric_id, enabled)

    @staticmethod
    def _row_color(block: dict) -> QColor:
        color = QColor(block.get("color") or "#ffffff")
        if block.get("enabled", True):
            return color
        return QColor(
            (color.red() + 90) // 2,
            (color.green() + 90) // 2,
            (color.blue() + 90) // 2,
        )

    def _on_item_changed(self, item: QListWidgetItem) -> None:
        if self._updating:
            return
        block = deepcopy(item.data(Qt.UserRole) or {})
        enabled = item.checkState() == Qt.Checked
        if bool(block.get("enabled", True)) == enabled:
            return
        block["enabled"] = enabled
        self._updating = True
        item.setData(Qt.UserRole, block)
        item.setForeground(self._row_color(block))
        self._updating = False
        self._emit()

    def set_enabled(self, metric_id: str, enabled: bool) -> None:
        for index in range(self._list.count()):
            item = self._list.item(index)
            block = item.data(Qt.UserRole) or {}
            if block.get("id") == metric_id:
                item.setCheckState(Qt.Checked if enabled else Qt.Unchecked)
                return

    def _edit_selected(self) -> None:
        item = self._list.currentItem()
        if item is not None:
            self._edit_item(item)

    def _edit_item(self, item: QListWidgetItem) -> None:
        block = item.data(Qt.UserRole) or {}
        dialog = BlockEditor(block, self)
        if dialog.exec() != QDialog.Accepted:
            return
        updated = dialog.result_block()
        replacement = self._make_item(updated)
        row = self._list.row(item)
        self._list.takeItem(row)
        self._list.insertItem(row, replacement)
        self._list.setCurrentRow(row)
        self._emit()

    def blocks(self) -> list[dict]:
        result = []
        for index in range(self._list.count()):
            item = self._list.item(index)
            block = item.data(Qt.UserRole)
            if isinstance(block, dict):
                saved = deepcopy(block)
                saved["enabled"] = item.checkState() == Qt.Checked
                result.append(saved)
        return normalize_layout(result)

    def reset_defaults(self) -> None:
        self.set_blocks(default_layout())
        self._emit()

    def _emit(self) -> None:
        self.changed.emit(self.blocks())
