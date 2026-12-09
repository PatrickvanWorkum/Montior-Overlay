"""Small custom widgets that give the control window its Steam-like look."""

from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
)
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import theme


class _IgnoreWheel:
    """Scrolling the settings page must never change the control under the cursor."""

    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt naming
        event.ignore()


class Dropdown(_IgnoreWheel, QComboBox):
    """A combo box with a hand-drawn chevron, since the stylesheet removes the native one."""

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(QColor(theme.ACCENT), 1.6)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        size = 4.0
        center_x = self.width() - 16.0
        center_y = self.height() / 2 - 1.0
        painter.drawLine(
            QPointF(center_x - size, center_y - size / 2), QPointF(center_x, center_y + size / 2)
        )
        painter.drawLine(
            QPointF(center_x, center_y + size / 2), QPointF(center_x + size, center_y - size / 2)
        )


class Slider(_IgnoreWheel, QSlider):
    pass


class SpinBox(_IgnoreWheel, QSpinBox):
    pass


class ToggleSwitch(QAbstractButton):
    """A pill switch, blue when on."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(46, 24)
        self._offset = 0.0
        self._animation = QPropertyAnimation(self, b"offset", self)
        self._animation.setDuration(130)
        self._animation.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._animate)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        return QSize(46, 24)

    def _animate(self, checked: bool) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._offset)
        self._animation.setEndValue(1.0 if checked else 0.0)
        self._animation.start()

    def setChecked(self, checked: bool) -> None:  # noqa: N802 - Qt naming
        super().setChecked(checked)
        self._offset = 1.0 if checked else 0.0
        self.update()

    def get_offset(self) -> float:
        return self._offset

    def set_offset(self, value: float) -> None:
        self._offset = value
        self.update()

    offset = Property(float, get_offset, set_offset)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)

        radius = self.height() / 2
        off_color = QColor(theme.GROOVE)
        custom = self.property("debugColor") or ""
        on_color = QColor(str(custom)) if custom else QColor(theme.ACCENT)
        track = QColor(
            int(off_color.red() + (on_color.red() - off_color.red()) * self._offset),
            int(off_color.green() + (on_color.green() - off_color.green()) * self._offset),
            int(off_color.blue() + (on_color.blue() - off_color.blue()) * self._offset),
        )
        painter.setBrush(track)
        painter.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), radius, radius)

        knob_margin = 3.0
        knob_diameter = self.height() - knob_margin * 2
        travel = self.width() - knob_diameter - knob_margin * 2
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(
            QRectF(knob_margin + travel * self._offset, knob_margin, knob_diameter, knob_diameter)
        )


class SettingRow(QFrame):
    """Label on the left, a control on the right."""

    def __init__(self, label: str, control: QWidget, hint: str = "") -> None:
        super().__init__()
        self.setObjectName("row")
        self.setMinimumHeight(32)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 2, 10, 2)
        layout.setSpacing(10)

        text_column = QVBoxLayout()
        text_column.setSpacing(2)
        title = QLabel(label)
        title.setObjectName("rowLabel")
        title.setWordWrap(True)
        text_column.addWidget(title)
        if hint:
            hint_label = QLabel(hint)
            hint_label.setObjectName("rowHint")
            hint_label.setWordWrap(True)
            text_column.addWidget(hint_label)

        layout.addLayout(text_column, 1)
        control.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        layout.addWidget(control, 0, Qt.AlignRight | Qt.AlignVCenter)
        self.control = control
