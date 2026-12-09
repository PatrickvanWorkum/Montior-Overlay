"""The small front-end control window, modelled on Steam's In Game settings page."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

import autostart
from config import POSITIONS, SettingsStore
from metrics import Snapshot
from . import theme
from .help import HelpDialog
from .layout_editor import LayoutEditor
from .debug_mode import DebugMode
from .widgets import Dropdown, SettingRow, Slider, SpinBox, ToggleSwitch

# Title-bar icon click. Windows reports it as a non-client left click on the system menu.
_WM_NCLBUTTONDOWN = 0x00A1
_HTSYSMENU = 3


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


class ControlWindow(QWidget):
    overlay_toggle_requested = Signal()
    reset_peaks_requested = Signal()
    exit_requested = Signal()
    visibility_changed = Signal(bool)

    def __init__(self, store: SettingsStore) -> None:
        super().__init__()
        self._store = store
        self.setWindowTitle("Monitor Overlay")
        self.setObjectName("page")
        self.setStyleSheet(theme.CONTROL_QSS)
        self.resize(660, 760)
        self.setMinimumSize(560, 480)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        page = QWidget()
        page.setObjectName("page")
        scroll.setWidget(page)

        self._layout = QVBoxLayout(page)
        self._layout.setContentsMargins(16, 10, 16, 12)
        self._layout.setSpacing(3)

        self._build_power()
        self._build_layout_section()
        self._build_monitor_section()
        self._build_startup_section()
        self._build_advanced_section()
        self._build_status_menu()
        self._build_footer()
        self._layout.addStretch(1)

        store.changed.connect(self._on_store_changed)
        self._sync_from_store()
        self._adopt_autostart_state()
        self._debug = DebugMode(self)
        self.set_power_state(self._power_on)

    # -- construction ---------------------------------------------------------
    def _add_title(self, text: str, object_name: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName(object_name)
        label.setWordWrap(True)
        self._layout.addWidget(label)
        # A little air under the heading so it sits above the first row.
        self._spacer(6)
        return label

    def _add_row(self, label: str, control: QWidget, hint: str = "") -> SettingRow:
        row = SettingRow(label, control, hint)
        self._layout.addWidget(row)
        return row

    def _spacer(self, height: int = 4) -> None:
        spacer = QFrame()
        spacer.setFixedHeight(height)
        self._layout.addWidget(spacer)

    @staticmethod
    def _slider(minimum: int, maximum: int) -> QSlider:
        slider = Slider(Qt.Horizontal)
        slider.setRange(minimum, maximum)
        slider.setFixedWidth(220)
        slider.setPageStep(5)
        return slider

    def _build_power(self) -> None:
        self.power_button = QPushButton("On")
        self.power_button.setObjectName("powerButton")
        self.power_button.setCursor(Qt.PointingHandCursor)
        self.power_button.setMinimumHeight(52)
        self.power_button.clicked.connect(self.overlay_toggle_requested.emit)
        self._layout.addWidget(self.power_button)
        self.set_power_state(True)

    def _build_monitor_section(self) -> None:
        self._spacer(16)
        self.position_box = Dropdown()
        for _, label in POSITIONS:
            self.position_box.addItem(label)
        self.position_box.currentIndexChanged.connect(
            lambda index: self._store.set("position", POSITIONS[index][0])
        )
        self._add_row("Show performance monitor", self.position_box)

        self.fps_graph_toggle = ToggleSwitch()
        self.fps_graph_toggle.toggled.connect(
            lambda checked: self._store.set("show_fps_graph", checked)
        )
        self._add_row("Show FPS Avg/Min Graph", self.fps_graph_toggle)

        self.core_graph_toggle = ToggleSwitch()
        self.core_graph_toggle.toggled.connect(
            lambda checked: self._store.set("show_core_graph", checked)
        )
        self._add_row("Show CPU Utilization Per-Core Graph", self.core_graph_toggle)

        self.text_scale_slider = self._slider(60, 250)
        self.text_scale_slider.valueChanged.connect(
            lambda value: self._store.set("text_scale", value / 100.0)
        )
        self._add_row("Text size scaling", self.text_scale_slider)

        self.contrast_slider = self._slider(0, 100)
        self.contrast_slider.valueChanged.connect(
            lambda value: self._store.set("text_contrast", value / 100.0)
        )
        self._add_row("Text contrast/saturation", self.contrast_slider)

        self.opacity_slider = self._slider(0, 100)
        self.opacity_slider.valueChanged.connect(
            lambda value: self._store.set("background_opacity", value / 100.0)
        )
        self._add_row("Background opacity", self.opacity_slider)

    def _build_layout_section(self) -> None:
        self._spacer(16)
        self.layout_editor = LayoutEditor(self._store.values.metric_layout)
        self.layout_editor.changed.connect(self._apply_layout)
        self.layout_editor.extras_changed.connect(self._apply_extra)
        self._layout.addWidget(self.layout_editor)

    def _build_startup_section(self) -> None:
        self._spacer(16)
        self._add_title("Startup and privileges", "sectionTitle")

        self.startup_toggle = ToggleSwitch()
        self.startup_toggle.toggled.connect(lambda _checked: self._apply_autostart())
        self._add_row("Start with Windows", self.startup_toggle)

        self.startup_elevated_toggle = ToggleSwitch()
        self.startup_elevated_toggle.toggled.connect(lambda _checked: self._apply_autostart())
        self._add_row("Start as Administrator", self.startup_elevated_toggle)

        privileges = QWidget()
        privilege_row = QHBoxLayout(privileges)
        privilege_row.setContentsMargins(0, 0, 0, 0)
        privilege_row.setSpacing(8)
        self.elevate_button = QPushButton("Restart as Administrator")
        self.elevate_button.setObjectName("elevateButton")
        self.elevate_button.clicked.connect(self._restart_elevated)
        self.perf_group_button = QPushButton("Join Performance Log Users")
        self.perf_group_button.setToolTip(
            "A one-off alternative to elevation: members of this group can start ETW "
            "traces, so FPS works without running as Administrator. Takes effect after "
            "you sign out and back in."
        )
        self.perf_group_button.clicked.connect(self._join_performance_group)
        privilege_row.addWidget(self.elevate_button)
        privilege_row.addWidget(self.perf_group_button)
        self._add_row("Elevation", privileges)

        self.autostart_status = QLabel("")
        self.autostart_status.setObjectName("description")
        self.autostart_status.setWordWrap(True)
        self.autostart_status.setVisible(False)
        self._layout.addWidget(self.autostart_status)

    def _build_advanced_section(self) -> None:
        self._spacer(16)
        self._add_title("Advanced", "sectionTitle")

        self.display_box = Dropdown()
        self.display_box.currentIndexChanged.connect(
            lambda index: self._store.set("screen_index", max(0, index))
        )
        self._refresh_displays()
        self._add_row("Display", self.display_box)

        self.interval_spin = SpinBox()
        self.interval_spin.setRange(100, 2000)
        self.interval_spin.setSingleStep(50)
        self.interval_spin.setSuffix(" ms")
        self.interval_spin.valueChanged.connect(
            lambda value: self._store.set("update_interval_ms", value)
        )
        self._add_row("Sampling interval", self.interval_spin)

        margins = QWidget()
        margin_row = QHBoxLayout(margins)
        margin_row.setContentsMargins(0, 0, 0, 0)
        margin_row.setSpacing(8)
        self._margin_link_touched = False
        self._last_snapshot: Snapshot | None = None
        self.margin_link = QCheckBox("X & Y together")
        self.margin_link.toggled.connect(self._on_margin_link)
        self.margin_x_label = QLabel("X")
        self.margin_y_label = QLabel("Y")
        self.margin_x_spin = SpinBox()
        self.margin_y_spin = SpinBox()
        for spin in (self.margin_x_spin, self.margin_y_spin):
            spin.setRange(0, 400)
            spin.setSuffix(" px")
            spin.setFixedWidth(88)
        self.margin_x_spin.valueChanged.connect(self._on_margin_x)
        self.margin_y_spin.valueChanged.connect(self._on_margin_y)
        for widget in (
            self.margin_link,
            self.margin_x_label,
            self.margin_x_spin,
            self.margin_y_label,
            self.margin_y_spin,
        ):
            margin_row.addWidget(widget)
        self._add_row("Distance from edges", margins)

        buttons = QWidget()
        button_row = QHBoxLayout(buttons)
        button_row.setContentsMargins(0, 0, 0, 0)
        button_row.setSpacing(8)
        reset_peaks = QPushButton("Reset min/max")
        reset_peaks.clicked.connect(self.reset_peaks_requested.emit)
        restore = QPushButton("Restore defaults")
        restore.clicked.connect(self._restore_defaults)
        button_row.addWidget(reset_peaks)
        button_row.addWidget(restore)
        self._add_row("Counters", buttons)

    def _build_status_menu(self) -> None:
        """Status lives in a dropdown opened from the window icon."""
        popup = QFrame(None, Qt.Popup | Qt.FramelessWindowHint)
        popup.setObjectName("page")
        popup.setStyleSheet(theme.CONTROL_QSS)
        popup.setMinimumWidth(620)
        layout = QVBoxLayout(popup)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(3)
        title = QLabel("Status")
        title.setObjectName("sectionTitle")
        layout.addWidget(title)

        self.fps_status = QLabel("-")
        self.gpu_status = QLabel("-")
        self.temp_status = QLabel("-")
        self.live_status = QLabel("-")
        self.privilege_status = QLabel(
            "Administrator" if autostart.is_elevated() else "Standard user"
        )
        rows = (
            ("Privileges", self.privilege_status),
            ("Frame rate source", self.fps_status),
            ("GPU source", self.gpu_status),
            ("CPU temperature source", self.temp_status),
            ("Live reading", self.live_status),
        )
        for label, value in rows:
            value.setObjectName("statusValue")
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            layout.addWidget(SettingRow(label, value))
        self._status_popup = popup

    def _build_footer(self) -> None:
        self._spacer(16)
        link = QPushButton("Learn about the performance monitor numbers here.")
        link.setObjectName("linkButton")
        link.setCursor(Qt.PointingHandCursor)
        link.setFlat(True)
        link.clicked.connect(self._show_numbers_help)
        self._layout.addWidget(link, 0, Qt.AlignLeft)

    # -- behaviour ------------------------------------------------------------
    def _refresh_displays(self) -> None:
        self.display_box.blockSignals(True)
        self.display_box.clear()
        for index, screen in enumerate(QApplication.screens(), start=1):
            size = screen.geometry()
            self.display_box.addItem(f"Display {index} ({size.width()}x{size.height()})")
        self.display_box.blockSignals(False)

    def _adopt_autostart_state(self) -> None:
        """The OS, not the config file, is the truth for autostart."""
        enabled, elevated = autostart.state()
        self._store.values.start_with_windows = enabled
        self._store.values.start_elevated = elevated
        for widget, value in (
            (self.startup_toggle, enabled),
            (self.startup_elevated_toggle, elevated),
        ):
            widget.blockSignals(True)
            widget.setChecked(value)
            widget.blockSignals(False)
        self.elevate_button.setEnabled(not autostart.is_elevated())
        self.elevate_button.setText(
            "Running as Administrator" if autostart.is_elevated() else "Restart as Administrator"
        )

    def _set_autostart_status(self, message: str) -> None:
        self.autostart_status.setText(message)
        self.autostart_status.setVisible(bool(message))

    def _apply_autostart(self) -> None:
        enabled = self.startup_toggle.isChecked()
        elevated = self.startup_elevated_toggle.isChecked()
        if elevated and not enabled:
            # "Start as Administrator" on its own means nothing; turn the parent on.
            enabled = True
            self.startup_toggle.blockSignals(True)
            self.startup_toggle.setChecked(True)
            self.startup_toggle.blockSignals(False)
        message = autostart.apply(enabled, elevated)
        self._store.set("start_with_windows", enabled)
        self._store.set("start_elevated", elevated)
        self._set_autostart_status(message)
        self._adopt_autostart_state()

    def _restart_elevated(self) -> None:
        if autostart.restart_elevated():
            self.exit_requested.emit()
        else:
            self._set_autostart_status("Elevation was declined.")

    def _join_performance_group(self) -> None:
        if autostart.add_to_performance_log_users():
            self._set_autostart_status(
                "Added to Performance Log Users. Sign out and back in, then FPS works "
                "without elevation."
            )
        else:
            self._set_autostart_status("Could not change group membership.")

    def _show_numbers_help(self) -> None:
        HelpDialog(self).exec()

    def set_power_state(self, on: bool) -> None:
        """Green while the bar is showing, red while it is hidden."""
        self._power_on = on
        debug = getattr(self, "_debug", None)
        if debug is not None and debug.restyle_power_button():
            return
        self.power_button.setText("On" if on else "Off")
        color = "#1c9b45" if on else "#c62828"
        hover = "#23b352" if on else "#d63b3b"
        self.power_button.setStyleSheet(
            "QPushButton {"
            f"background: {color}; color: white; font-size: 18px; font-weight: 700;"
            "padding: 8px 16px; border: none; border-radius: 4px;"
            "}"
            f"QPushButton:hover {{ background: {hover}; }}"
        )

    def _restore_defaults(self) -> None:
        self._store.reset()

    def _apply_margin_mode(self) -> None:
        separate = not self.margin_link.isChecked()
        self.margin_x_label.setVisible(separate)
        self.margin_y_label.setVisible(separate)
        self.margin_y_spin.setVisible(separate)

    def _on_margin_link(self, checked: bool) -> None:
        self._margin_link_touched = True
        self._apply_margin_mode()
        if not checked:
            return
        value = self.margin_x_spin.value()
        self.margin_y_spin.blockSignals(True)
        self.margin_y_spin.setValue(value)
        self.margin_y_spin.blockSignals(False)
        self._store.set("margin_x", value)
        self._store.set("margin_y", value)

    def _on_margin_x(self, value: int) -> None:
        self._store.set("margin_x", value)
        if not self.margin_link.isChecked():
            return
        self.margin_y_spin.blockSignals(True)
        self.margin_y_spin.setValue(value)
        self.margin_y_spin.blockSignals(False)
        self._store.set("margin_y", value)

    def _on_margin_y(self, value: int) -> None:
        self._store.set("margin_y", value)
        if not self.margin_link.isChecked():
            return
        self.margin_x_spin.blockSignals(True)
        self.margin_x_spin.setValue(value)
        self.margin_x_spin.blockSignals(False)
        self._store.set("margin_x", value)

    def nativeEvent(self, event_type, message):  # noqa: N802 - Qt naming
        if bytes(event_type) == b"windows_generic_MSG":
            msg = _MSG.from_address(int(message))
            if msg.message == _WM_NCLBUTTONDOWN and int(msg.wParam) == _HTSYSMENU:
                QTimer.singleShot(0, self._show_status_menu)
                return True, 0
        return False, 0

    def _show_status_menu(self) -> None:
        popup = self._status_popup
        if popup.isVisible():
            popup.hide()
            return
        popup.adjustSize()
        popup.move(self.mapToGlobal(QPoint(0, 0)))
        popup.show()

    def _apply_extra(self, metric_id: str, enabled: bool) -> None:
        setting = {"cpu_temp": "kernel_metrics", "gpu_temp": "show_gpu_temp"}.get(metric_id)
        if setting is not None:
            self._store.set(setting, enabled)

    def _apply_layout(self, blocks: list) -> None:
        self._store.set("metric_layout", blocks)
        flags = {block["id"]: bool(block.get("enabled", True)) for block in blocks}
        for metric_id, setting in (
            ("disk", "show_disk"),
            ("net", "show_network"),
            ("app", "show_app_usage"),
            ("clock", "show_clock"),
        ):
            if metric_id in flags:
                self._store.set(setting, flags[metric_id])

    def _on_store_changed(self, _name: str) -> None:
        self._sync_from_store()

    def _sync_from_store(self) -> None:
        settings = self._store.values
        widgets = [
            (self.position_box, "setCurrentIndex", [key for key, _ in POSITIONS].index(settings.position)),
            (self.fps_graph_toggle, "setChecked", settings.show_fps_graph),
            (self.core_graph_toggle, "setChecked", settings.show_core_graph),
            (self.text_scale_slider, "setValue", int(round(settings.text_scale * 100))),
            (self.contrast_slider, "setValue", int(round(settings.text_contrast * 100))),
            (self.opacity_slider, "setValue", int(round(settings.background_opacity * 100))),
            (self.interval_spin, "setValue", settings.update_interval_ms),
            (self.margin_x_spin, "setValue", settings.margin_x),
            (self.margin_y_spin, "setValue", settings.margin_y),
            (self.display_box, "setCurrentIndex", settings.screen_index),
        ]
        for widget, setter, value in widgets:
            widget.blockSignals(True)
            getattr(widget, setter)(value)
            widget.blockSignals(False)
        if not self._margin_link_touched:
            self.margin_link.blockSignals(True)
            self.margin_link.setChecked(settings.margin_x == settings.margin_y)
            self.margin_link.blockSignals(False)
        self._apply_margin_mode()
        if self.layout_editor.blocks() != settings.metric_layout:
            self.layout_editor.set_blocks(settings.metric_layout)
        self.layout_editor.set_extras(settings.kernel_metrics, settings.show_gpu_temp)

    def set_sources(self, sources: dict) -> None:
        detail = sources.get("fps_detail") or ""
        fps_text = sources.get("fps", "unavailable")
        if fps_text != "PresentMon" and detail:
            fps_text = f"{fps_text} ({detail})"
        self.fps_status.setText(fps_text)
        self.gpu_status.setText(sources.get("gpu", "unavailable"))

    def update_status(self, snapshot: Snapshot) -> None:
        self._last_snapshot = snapshot
        if self.isVisible():
            self._paint_status(snapshot)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().showEvent(event)
        self.visibility_changed.emit(True)
        if self._last_snapshot is not None:
            self._paint_status(self._last_snapshot)

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().hideEvent(event)
        self.visibility_changed.emit(False)

    def _paint_status(self, snapshot: Snapshot) -> None:
        source = snapshot.cpu_temp_source
        if source != self.temp_status.text():
            self.temp_status.setText(source)
        fps = "--" if snapshot.fps is None else f"{snapshot.fps:.0f}"
        gpu = "--" if snapshot.gpu_util is None else f"{snapshot.gpu_util:.0f}%"
        text = (
            f"{fps} FPS   CPU {snapshot.cpu_total:.0f}%   GPU {gpu}   "
            f"RAM {snapshot.ram_used_gb:.1f}/{snapshot.ram_total_gb:.1f} GB"
        )
        if text != self.live_status.text():
            self.live_status.setText(text)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        event.ignore()
        self.hide()
