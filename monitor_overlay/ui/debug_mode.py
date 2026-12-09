"""Click-to-edit mode for the settings window.

Shift+` is handled only while this window is focused. It is not a system-wide
keyboard hook, so it does not take keys away from other programs.
"""

from __future__ import annotations

import json
import re

from PySide6.QtCore import QEvent, QObject, QPoint, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFontComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QScrollBar,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import config_dir
from . import theme
from .widgets import Dropdown, SettingRow, Slider, SpinBox, ToggleSwitch

_TEXT_TYPES = (QLabel, QPushButton, QCheckBox)
_BASE_TITLE = "Monitor Overlay"


def _safe(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return cleaned[:96] or "item"


def _style_path() -> str:
    return str(config_dir() / "debug_style.json")


class _Highlight(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        from PySide6.QtGui import QPainter, QPen

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(QColor(theme.ACCENT))
        pen.setWidth(2)
        painter.setPen(pen)
        painter.drawRect(self.rect().adjusted(1, 1, -1, -1))


class _Editor(QDialog):
    """Edits one widget. Text widgets get wording and font; everything else gets a colour."""

    def __init__(self, debug: "DebugMode") -> None:
        super().__init__(debug.window)
        self._debug = debug
        self._widget: QWidget | None = None
        self._loading = False
        self.setObjectName("page")
        self.setStyleSheet(
            theme.CONTROL_QSS
            + "QLineEdit { background: #2b2e33; color: white; border: none; "
            "border-radius: 3px; padding: 4px 8px; }"
        )
        self.setModal(False)
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        from PySide6.QtWidgets import QLineEdit

        self._text_label = QLabel("Text")
        self._text = QLineEdit()
        self._text.textChanged.connect(self._push)
        layout.addWidget(self._text_label)
        layout.addWidget(self._text)

        self._color_button = QPushButton()
        self._color_button.setFixedHeight(28)
        self._color_button.clicked.connect(self._pick_color)
        color_row = QHBoxLayout()
        self._color_caption = QLabel("Colour")
        color_row.addWidget(self._color_caption)
        color_row.addStretch(1)
        color_row.addWidget(self._color_button)
        layout.addLayout(color_row)

        self._fill_button = QPushButton()
        self._fill_button.setFixedHeight(28)
        self._fill_button.clicked.connect(self._pick_fill)
        fill_row = QHBoxLayout()
        self._fill_caption = QLabel("Fill")
        fill_row.addWidget(self._fill_caption)
        fill_row.addStretch(1)
        fill_row.addWidget(self._fill_button)
        layout.addLayout(fill_row)

        font_row = QHBoxLayout()
        self._font_caption = QLabel("Font")
        self._font = QFontComboBox()
        self._font.currentFontChanged.connect(lambda _font: self._push())
        self._size = SpinBox()
        self._size.setRange(8, 72)
        self._size.setSuffix(" px")
        self._size.valueChanged.connect(lambda _value: self._push())
        font_row.addWidget(self._font_caption)
        font_row.addWidget(self._font, 1)
        font_row.addWidget(self._size)
        layout.addLayout(font_row)
        self._font_row_widgets = (self._font_caption, self._font, self._size)

        marks = QHBoxLayout()
        self._bold = QCheckBox("Bold")
        self._italic = QCheckBox("Italic")
        self._underline = QCheckBox("Underline")
        for box in (self._bold, self._italic, self._underline):
            box.toggled.connect(lambda _checked: self._push())
            marks.addWidget(box)
        marks.addStretch(1)
        layout.addLayout(marks)
        self._marks = (self._bold, self._italic, self._underline)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        reset = QPushButton("Reset")
        reset.clicked.connect(self._reset)
        close = QPushButton("Close")
        close.clicked.connect(self.hide)
        buttons.addWidget(reset)
        buttons.addWidget(close)
        layout.addLayout(buttons)

        self._color = QColor("#ffffff")
        self._fill = QColor(theme.CONTROL_BG)

    def load(self, widget: QWidget) -> None:
        self._widget = widget
        self._loading = True
        text_mode = isinstance(widget, _TEXT_TYPES)
        wording = text_mode and widget.objectName() != "powerButton"
        self.setWindowTitle("Edit text" if text_mode else "Edit colour")
        self._text_label.setVisible(wording)
        self._text.setVisible(wording)
        for widget_item in (*self._font_row_widgets, *self._marks):
            widget_item.setVisible(text_mode)
        show_fill = isinstance(widget, QPushButton)
        self._fill_caption.setVisible(show_fill)
        self._fill_button.setVisible(show_fill)
        self._color_caption.setText("Text colour" if text_mode else "Colour")

        style = self._debug.style_for(widget)
        if text_mode:
            current = widget.text()
            self._text.setText(style.get("text") or current)
            self._color = QColor(style.get("color") or self._guess_color(widget))
            self._fill = QColor(style.get("fill") or self._guess_fill(widget))
            self._font.setCurrentFont(QFont(style.get("font_family") or "Segoe UI"))
            self._size.setValue(int(style.get("font_size") or self._guess_size(widget)))
            self._bold.setChecked(bool(style.get("bold", self._guess_bold(widget))))
            self._italic.setChecked(bool(style.get("italic", False)))
            self._underline.setChecked(bool(style.get("underline", False)))
        else:
            self._color = QColor(style.get("color") or self._guess_color(widget))
        self._paint_swatch(self._color_button, self._color)
        self._paint_swatch(self._fill_button, self._fill)
        self._loading = False
        self.show()
        self.raise_()
        self.activateWindow()

    def _guess_color(self, widget: QWidget) -> str:
        if isinstance(widget, ToggleSwitch):
            return theme.ACCENT
        if isinstance(widget, (QSlider, Slider)):
            return theme.ACCENT
        if isinstance(widget, SettingRow):
            return theme.ROW_BG
        if isinstance(widget, (QComboBox, QSpinBox, QPushButton, QListWidget)):
            return theme.CONTROL_BG
        if widget.objectName() in ("description", "rowHint", "statusValue"):
            return theme.TEXT_MUTED
        return theme.TEXT

    def _guess_fill(self, widget: QWidget) -> str:
        if widget.objectName() == "powerButton":
            return "#1c9b45" if getattr(self._debug.window, "_power_on", True) else "#c62828"
        if widget.objectName() == "linkButton":
            return theme.WINDOW_BG
        return theme.CONTROL_BG

    def _guess_size(self, widget: QWidget) -> int:
        name = widget.objectName()
        if name == "pageTitle":
            return 23
        if name == "sectionTitle":
            return 15
        if name == "powerButton":
            return 18
        if name in ("description", "statusValue"):
            return 12
        if name == "rowHint":
            return 11
        return 13

    def _guess_bold(self, widget: QWidget) -> bool:
        return widget.objectName() in ("pageTitle", "sectionTitle", "powerButton")

    def _paint_swatch(self, button: QPushButton, color: QColor) -> None:
        button.setStyleSheet(
            f"background: {color.name()}; color: white; border-radius: 3px; "
            f"border: 1px solid {theme.BORDER}; min-width: 88px;"
        )
        button.setText(color.name())

    def _pick_color(self) -> None:
        chosen = QColorDialog.getColor(self._color, self, "Colour")
        if not chosen.isValid():
            return
        self._color = chosen
        self._paint_swatch(self._color_button, chosen)
        self._push()

    def _pick_fill(self) -> None:
        chosen = QColorDialog.getColor(self._fill, self, "Fill")
        if not chosen.isValid():
            return
        self._fill = chosen
        self._paint_swatch(self._fill_button, chosen)
        self._push()

    def _push(self) -> None:
        widget = self._widget
        if self._loading or widget is None:
            return
        if isinstance(widget, _TEXT_TYPES):
            fields = {
                "color": self._color.name(),
                "font_family": self._font.currentFont().family(),
                "font_size": int(self._size.value()),
                "bold": self._bold.isChecked(),
                "italic": self._italic.isChecked(),
                "underline": self._underline.isChecked(),
            }
            if widget.objectName() != "powerButton":
                fields["text"] = self._text.text()
            if isinstance(widget, QPushButton):
                fields["fill"] = self._fill.name()
        else:
            fields = {"color": self._color.name()}
        self._debug.write(widget, fields)

    def _reset(self) -> None:
        if self._widget is not None:
            self._debug.reset(self._widget)
            self.load(self._widget)


class DebugMode(QObject):
    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.window = window
        self._active = False
        self._hover: QWidget | None = None
        self._by_id: dict[str, QWidget] = {}
        self._overrides = self._load()

        self._banner = QLabel(
            "Debug mode. Click wording to edit the text, colour, font, size and bold. "
            "Click a row, switch, slider or other fill to change its colour. "
            "Press Shift+` again to leave."
        )
        self._banner.setObjectName("debugBanner")
        self._banner.setWordWrap(True)
        self._banner.setStyleSheet(
            f"background: {theme.ACCENT}; color: white; padding: 8px 12px; font-weight: 700;"
        )
        self._banner.hide()
        window.layout().insertWidget(0, self._banner)

        self._highlight = _Highlight(window)
        self._editor = _Editor(self)
        self._editor.hide()

        self._assign_ids()
        self._apply_all()

        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
        window.destroyed.connect(self._detach)

    def style_for(self, widget: QWidget) -> dict:
        debug_id = widget.property("debugId")
        style = self._overrides.get(debug_id)
        return dict(style) if isinstance(style, dict) else {}

    def write(self, widget: QWidget, fields: dict) -> None:
        debug_id = widget.property("debugId")
        if not debug_id:
            return
        self._overrides[str(debug_id)] = fields
        self._save()
        self._apply_all()

    def reset(self, widget: QWidget) -> None:
        debug_id = str(widget.property("debugId") or "")
        self._overrides.pop(debug_id, None)
        self._save()
        if isinstance(widget, _TEXT_TYPES) and widget.objectName() != "powerButton":
            original = widget.property("debugOriginalText")
            if original:
                widget.setText(str(original))
        if isinstance(widget, ToggleSwitch):
            widget.setProperty("debugColor", "")
            widget.update()
        self._apply_all()

    def restyle_power_button(self) -> bool:
        button = getattr(self.window, "power_button", None)
        if button is None:
            return False
        style = self.style_for(button)
        if not style:
            return False
        on = getattr(self.window, "_power_on", True)
        custom = style.get("text") or ""
        text = custom if custom not in ("", "On", "Off") else ("On" if on else "Off")
        fill = style.get("fill") or ("#1c9b45" if on else "#c62828")
        color = style.get("color") or "#ffffff"
        family = style.get("font_family") or "Segoe UI"
        size = int(style.get("font_size") or 18)
        weight = 700 if style.get("bold", True) else 400
        italic = "italic" if style.get("italic") else "normal"
        decoration = "underline" if style.get("underline") else "none"
        button.setText(str(text))
        button.setStyleSheet(
            "QPushButton {"
            f"background: {fill}; color: {color}; font-family: \"{family}\"; "
            f"font-size: {size}px; font-weight: {weight}; font-style: {italic}; "
            f"text-decoration: {decoration}; "
            "padding: 8px 16px; border: none; border-radius: 4px;"
            "}"
            f"QPushButton:hover {{ background: {fill}; }}"
        )
        return True

    def toggle(self) -> None:
        self._active = not self._active
        self._banner.setVisible(self._active)
        self.window.setWindowTitle(_BASE_TITLE + (" — debug" if self._active else ""))
        if self._active:
            self.window.show()
            self.window.raise_()
            self.window.activateWindow()
            return
        self._highlight.hide()
        self._hover = None
        self._editor.hide()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt naming
        try:
            window_alive = self.window is not None
        except RuntimeError:
            return False
        if not window_alive:
            return False
        if event.type() == QEvent.KeyPress:
            return self._on_key(event)
        if not self._active or not isinstance(obj, QWidget):
            return False
        try:
            if obj.window() is not self.window:
                return False
        except RuntimeError:
            return False
        if event.type() == QEvent.MouseMove:
            self._track(obj)
            return False
        if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            if isinstance(obj, QScrollBar) or obj is self._banner:
                return False
            target = self._target(obj)
            if target is None:
                return False
            self._editor.load(target)
            return True
        return False

    def _on_key(self, event) -> bool:
        if not (event.modifiers() & Qt.ShiftModifier):
            return False
        if event.key() not in (Qt.Key_QuoteLeft, Qt.Key_AsciiTilde):
            return False
        app = QApplication.instance()
        active = app.activeWindow() if app is not None else None
        if active is not self.window and active is not self._editor:
            return False
        self.toggle()
        return True

    def _detach(self) -> None:
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)

    def _assign_ids(self) -> None:
        used: set[str] = set()
        for widget in self.window.findChildren(QWidget):
            if widget is self._banner or widget is self._highlight:
                continue
            key = self._semantic_key(widget)
            if not key:
                continue
            base = key
            number = 2
            while key in used:
                key = f"{base}-{number}"
                number += 1
            used.add(key)
            widget.setProperty("debugId", key)
            if isinstance(widget, _TEXT_TYPES):
                widget.setProperty("debugOriginalText", widget.text())
            if isinstance(widget, QListWidget):
                widget.setProperty("debugOriginalSheet", widget.styleSheet())
            self._by_id[key] = widget

    def _semantic_key(self, widget: QWidget) -> str:
        if widget.objectName() == "page" and widget is not self.window:
            return "page-background"
        if isinstance(widget, QLabel):
            if widget.objectName() == "statusValue":
                caption = self._row_caption(widget)
                return _safe(f"status-{caption}") if caption else ""
            text = widget.text().strip()
            if not text:
                return ""
            return _safe(f"{widget.objectName() or 'label'}-{text}")
        if isinstance(widget, SettingRow):
            caption = self._row_caption(widget) or ""
            # The row's own caption is its child, not an ancestor.
            if not caption:
                for label in widget.findChildren(QLabel):
                    if label.objectName() == "rowLabel":
                        caption = label.text().strip()
                        break
            return _safe(f"row-{caption}") if caption else ""
        if isinstance(widget, (SpinBox, Slider, Dropdown, ToggleSwitch)):
            caption = self._row_caption(widget) or widget.objectName() or widget.__class__.__name__
            siblings = []
            row = self._row_of(widget)
            if row is not None:
                siblings = [child for child in row.findChildren(type(widget)) if self._row_of(child) is row]
            index = siblings.index(widget) if widget in siblings else 0
            return _safe(f"{widget.__class__.__name__}-{caption}-{index}")
        if isinstance(widget, QPushButton):
            if widget.objectName():
                return _safe(widget.objectName())
            text = widget.text().strip()
            return _safe(f"button-{text}") if text else ""
        if isinstance(widget, QCheckBox):
            text = widget.text().strip()
            return _safe(f"check-{text}") if text else ""
        if isinstance(widget, QListWidget):
            return "metric-list"
        return ""

    def _row_of(self, widget: QWidget) -> SettingRow | None:
        parent = widget.parentWidget()
        while parent is not None and parent is not self.window:
            if isinstance(parent, SettingRow):
                return parent
            parent = parent.parentWidget()
        return None

    def _row_caption(self, widget: QWidget) -> str:
        row = widget if isinstance(widget, SettingRow) else self._row_of(widget)
        if row is None:
            return ""
        for label in row.findChildren(QLabel):
            if label.objectName() == "rowLabel":
                return label.text().strip()
        return ""

    def _target(self, widget: QWidget) -> QWidget | None:
        current: QWidget | None = widget
        while current is not None and current is not self.window:
            if current is self._banner or current is self._highlight:
                return None
            if isinstance(current, (QSpinBox, QComboBox, QSlider, ToggleSwitch, QListWidget, SettingRow)):
                if current.property("debugId"):
                    return current
            if isinstance(current, _TEXT_TYPES) and current.property("debugId"):
                return current
            if current.property("debugId") == "page-background":
                return current
            current = current.parentWidget()
        return None

    def _track(self, widget: QWidget) -> None:
        target = self._target(widget)
        if target is self._hover:
            self._place_highlight(target)
            return
        self._hover = target
        self._place_highlight(target)

    def _place_highlight(self, widget: QWidget | None) -> None:
        if not self._active or widget is None or not widget.isVisible():
            self._highlight.hide()
            return
        origin = widget.mapTo(self.window, QPoint(0, 0))
        self._highlight.setGeometry(origin.x(), origin.y(), widget.width(), widget.height())
        self._highlight.raise_()
        self._highlight.show()

    def _apply_all(self) -> None:
        self.window.setStyleSheet(theme.CONTROL_QSS + self._extra_qss())
        for debug_id, widget in self._by_id.items():
            self._apply_one(widget, self._overrides.get(debug_id))
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        if hasattr(self.window, "set_power_state"):
            self.window.set_power_state(getattr(self.window, "_power_on", True))

    def _apply_one(self, widget: QWidget, style: dict | None) -> None:
        if widget is getattr(self.window, "power_button", None):
            return
        if isinstance(widget, _TEXT_TYPES) and style and "text" in style:
            widget.setText(str(style["text"]))
        if isinstance(widget, ToggleSwitch):
            widget.setProperty("debugColor", (style or {}).get("color") or "")
            widget.update()
        if isinstance(widget, QListWidget):
            if style and style.get("color"):
                self._paint_list(widget, str(style["color"]))
            else:
                original = widget.property("debugOriginalSheet")
                if original:
                    widget.setStyleSheet(str(original))

    def _paint_list(self, widget: QListWidget, color: str) -> None:
        widget.setStyleSheet(
            f"QListWidget {{ background: {color}; border: none; }}"
            f"QListWidget::item {{ background: {theme.ROW_BG}; margin-bottom: 2px; "
            "padding: 3px 10px; border-radius: 3px; }"
            f"QListWidget::item:selected {{ background: {theme.CONTROL_BG}; }}"
        )

    def _extra_qss(self) -> str:
        blocks: list[str] = []
        power = getattr(self.window, "power_button", None)
        for debug_id, style in self._overrides.items():
            widget = self._by_id.get(debug_id)
            if widget is None or widget is power or isinstance(widget, (ToggleSwitch, QListWidget)):
                continue
            rule = self._rule(widget, debug_id, style)
            if rule:
                blocks.append(rule)
        if not blocks:
            return ""
        return "\n" + "\n".join(blocks)

    def _selector(self, widget: QWidget, debug_id: str) -> str:
        if isinstance(widget, QLabel):
            kind = "QLabel"
        elif isinstance(widget, QPushButton):
            kind = "QPushButton"
        elif isinstance(widget, QCheckBox):
            kind = "QCheckBox"
        elif isinstance(widget, QSlider):
            kind = "QSlider"
        elif isinstance(widget, QComboBox):
            kind = "QComboBox"
        elif isinstance(widget, QSpinBox):
            kind = "QSpinBox"
        elif isinstance(widget, QFrame):
            kind = "QFrame"
        else:
            kind = "QWidget"
        name = widget.objectName()
        if name:
            return f'{kind}#{name}[debugId="{debug_id}"]'
        return f'{kind}[debugId="{debug_id}"]'

    def _rule(self, widget: QWidget, debug_id: str, style: dict) -> str:
        selector = self._selector(widget, debug_id)
        if isinstance(widget, QSlider):
            color = style.get("color")
            return f"{selector}::sub-page:horizontal {{ background: {color}; }}" if color else ""
        declarations: list[str] = []
        if isinstance(widget, _TEXT_TYPES):
            if style.get("color"):
                declarations.append(f"color: {style['color']};")
            if style.get("font_family"):
                declarations.append(f"font-family: \"{style['font_family']}\";")
            if style.get("font_size"):
                declarations.append(f"font-size: {int(style['font_size'])}px;")
            if "bold" in style:
                declarations.append(f"font-weight: {700 if style.get('bold') else 400};")
            if style.get("italic"):
                declarations.append("font-style: italic;")
            if style.get("underline"):
                declarations.append("text-decoration: underline;")
            if isinstance(widget, QPushButton) and style.get("fill"):
                declarations.append(f"background: {style['fill']};")
        elif style.get("color"):
            declarations.append(f"background: {style['color']};")
        if not declarations:
            return ""
        return selector + " { " + " ".join(declarations) + " }"

    def _load(self) -> dict:
        try:
            with open(_style_path(), encoding="utf-8") as handle:
                raw = json.load(handle)
        except (OSError, ValueError):
            return {}
        return raw if isinstance(raw, dict) else {}

    def _save(self) -> None:
        path = config_dir() / "debug_style.json"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if not self._overrides:
                path.unlink(missing_ok=True)
                return
            path.write_text(json.dumps(self._overrides, indent=2), encoding="utf-8")
        except OSError:
            pass
