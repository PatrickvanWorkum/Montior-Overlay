"""Application entry point: tray icon and wiring."""

from __future__ import annotations

import gc
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from config import SettingsStore
from metrics import MetricsCollector
from ui.control import ControlWindow
from ui.overlay import OverlayWindow


def _icon_file() -> str | None:
    candidates = [Path(__file__).resolve().parent / "assets" / "icon.ico"]
    bundle = getattr(sys, "_MEIPASS", "")
    if bundle:
        candidates.insert(0, Path(bundle) / "assets" / "icon.ico")
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _tray_icon() -> QIcon:
    path = _icon_file()
    if path:
        return QIcon(path)
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setPen(Qt.NoPen)
    for index, (height, color) in enumerate(
        [(10, QColor(92, 219, 92)), (20, QColor(237, 233, 123)), (28, QColor(255, 123, 138))]
    ):
        painter.setBrush(color)
        painter.drawRect(5 + index * 8, 30 - height, 6, height)
    painter.end()
    return QIcon(pixmap)


class MonitorOverlayApp:
    def __init__(self, argv: list[str]) -> None:
        self.app = QApplication(argv)
        self.app.setApplicationName("Monitor Overlay")
        self.app.setQuitOnLastWindowClosed(False)
        self._icon = _tray_icon()
        self.app.setWindowIcon(self._icon)

        self.store = SettingsStore()
        self.overlay = OverlayWindow(self.store)
        self.control = ControlWindow(self.store)

        self.collector = MetricsCollector(self.store)
        self._connect_collector()

        self.control.overlay_toggle_requested.connect(self.overlay.toggle_overlay)
        self.control.reset_peaks_requested.connect(self._reset_peaks)
        self.control.exit_requested.connect(self.quit)
        self.overlay.visibility_changed.connect(self._on_overlay_visibility)
        self.control.visibility_changed.connect(self._on_settings_visibility)
        self.store.changed.connect(self._on_setting_changed)
        self._overlay_on = self.store.values.position != "off"
        self._settings_on = False

        self._build_tray()

    def _connect_collector(self) -> None:
        self.collector.updated.connect(self.overlay.set_snapshot)
        self.collector.updated.connect(self.control.update_status)
        self.collector.sources.connect(self.control.set_sources)

    def _reset_peaks(self) -> None:
        self.collector.request_reset()

    def _restart_collector(self) -> None:
        self.collector.stop()
        self.collector = MetricsCollector(self.store)
        self._connect_collector()
        self.collector.set_demand(self._overlay_on or self._settings_on)
        self.collector.start()

    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(self._icon, self.app)
        self.tray.setToolTip("Monitor Overlay")
        menu = QMenu()

        self.toggle_action = QAction("Turn overlay off", menu)
        self.toggle_action.triggered.connect(self.overlay.toggle_overlay)
        settings_action = QAction("Settings...", menu)
        settings_action.triggered.connect(self._show_control)
        reset_action = QAction("Reset min/max", menu)
        reset_action.triggered.connect(self.collector.request_reset)
        quit_action = QAction("Exit", menu)
        quit_action.triggered.connect(self.quit)

        for action in (self.toggle_action, settings_action, reset_action):
            menu.addAction(action)
        menu.addSeparator()
        menu.addAction(quit_action)
        menu.setStyleSheet(
            "QMenu { background: #1e2024; color: white; border: 1px solid #2a2d33; padding: 6px; }"
            "QMenu::item { padding: 7px 22px; border-radius: 3px; }"
            "QMenu::item:selected { background: #343841; }"
        )

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self._show_control() if reason == QSystemTrayIcon.Trigger else None
        )
        self.tray.show()

    def _show_control(self) -> None:
        self.control.show()
        self.control.raise_()
        self.control.activateWindow()

    def _on_overlay_visibility(self, on: bool) -> None:
        self._overlay_on = on
        self.toggle_action.setText("Turn overlay off" if on else "Turn overlay on")
        self.control.set_power_state(on)
        self._set_demand()

    def _on_settings_visibility(self, on: bool) -> None:
        self._settings_on = on
        self._set_demand()

    def _set_demand(self) -> None:
        self.collector.set_demand(self._overlay_on or self._settings_on)

    def _on_setting_changed(self, name: str) -> None:
        if name in ("kernel_metrics", "*"):
            self.collector.set_kernel_metrics(self.store.values.kernel_metrics)
        if name in ("presentmon_path", "lhm_port"):
            self._restart_collector()

    def quit(self) -> None:
        self.collector.stop()
        self.overlay.hide()
        self.app.quit()

    def run(self, show_settings: bool = True) -> int:
        # Startup objects stay put for the life of the process. Scanning them on
        # every collection is pure overhead once the bar is up.
        gc.collect()
        gc.freeze()
        gc.set_threshold(4000, 20, 20)
        self._settings_on = show_settings
        self._set_demand()
        self.collector.start()
        self.overlay.start()
        if show_settings:
            self._show_control()
        return self.app.exec()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    show_settings = "--tray" not in argv
    app = MonitorOverlayApp(argv)
    return app.run(show_settings=show_settings)
