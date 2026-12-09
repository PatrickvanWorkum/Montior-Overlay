"""Renders the overlay across every setting combination and checks it stays on screen.

Run with: .venv\\Scripts\\python.exe tests\\test_overlay_layout.py
"""

from __future__ import annotations

import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication  # noqa: E402

from monitor_overlay.config import DETAIL_LEVELS, POSITIONS, SettingsStore  # noqa: E402
from monitor_overlay.metrics import Snapshot  # noqa: E402
from monitor_overlay.ui.control import ControlWindow  # noqa: E402
from monitor_overlay.ui.overlay import OverlayWindow  # noqa: E402
from tools.render_preview import SAMPLE  # noqa: E402

EXTRA_FIELDS = ("show_gpu_temp", "show_disk", "show_network", "show_app_usage", "show_clock")


def test_every_combination_stays_on_screen(app: QApplication) -> None:
    store = SettingsStore()
    overlay = OverlayWindow(store)
    overlay._snapshot = SAMPLE
    screen = app.primaryScreen().geometry()

    checked = 0
    for position, _ in POSITIONS:
        for level in range(len(DETAIL_LEVELS)):
            for scale in (0.6, 1.0, 2.5):
                for extras in (False, True):
                    store.values.position = position
                    store.values.detail_level = level
                    store.values.text_scale = scale
                    for field in EXTRA_FIELDS:
                        setattr(store.values, field, extras)
                    overlay.refresh()
                    checked += 1
                    if position == "off":
                        assert not overlay.isVisible(), "'Off' must hide the bar"
                        continue
                    assert screen.contains(overlay.geometry()), (
                        f"off screen: {position} level={level} scale={scale} "
                        f"extras={extras} {overlay.geometry()}"
                    )
    print(f"{checked} combinations stay on screen")


def test_missing_data_renders(app: QApplication) -> None:
    """Every field is None at startup and on machines without the sensors."""
    store = SettingsStore()
    overlay = OverlayWindow(store)
    overlay._snapshot = Snapshot()
    for level in range(len(DETAIL_LEVELS)):
        store.values.detail_level = level
        for field in EXTRA_FIELDS:
            setattr(store.values, field, True)
        overlay.refresh()
        assert overlay.width() > 0 and overlay.height() > 0
    print("empty snapshot renders at every detail level")


def test_graph_toggles(app: QApplication) -> None:
    store = SettingsStore()
    overlay = OverlayWindow(store)
    overlay._snapshot = SAMPLE
    widths = {}
    for fps_graph, core_graph in itertools.product((False, True), repeat=2):
        store.values.show_fps_graph = fps_graph
        store.values.show_core_graph = core_graph
        overlay.refresh()
        widths[(fps_graph, core_graph)] = overlay.width()
    assert widths[(True, True)] > widths[(False, False)], widths
    print("graph toggles change the bar width")


def test_control_window_reflects_the_store(app: QApplication) -> None:
    store = SettingsStore()
    store.values.text_scale = 1.4
    store.values.show_disk = True
    control = ControlWindow(store)
    assert control.text_scale_slider.value() == 140
    disk = next(block for block in control.layout_editor.blocks() if block["id"] == "disk")
    assert "enabled" in disk
    assert control.margin_x_spin.value() == store.values.margin_x
    assert control.margin_y_spin.value() == store.values.margin_y

    control.text_scale_slider.setValue(150)
    assert store.values.text_scale == 1.5, "changing a control must update the store"
    control.text_scale_slider.setValue(140)
    control.layout_editor.set_enabled("net", True)
    assert store.values.show_network is True
    control.layout_editor.set_enabled("net", False)
    assert store.values.show_network is False
    control.margin_link.setChecked(False)
    control.margin_x_spin.setValue(24)
    control.margin_y_spin.setValue(4)
    assert store.values.margin_x == 24
    assert store.values.margin_y == 4
    control.margin_link.setChecked(True)
    control.margin_x_spin.setValue(12)
    assert store.values.margin_x == 12
    assert store.values.margin_y == 12
    print("control window and store stay in sync")


if __name__ == "__main__":
    application = QApplication([])
    test_every_combination_stays_on_screen(application)
    test_missing_data_renders(application)
    test_graph_toggles(application)
    test_control_window_reflects_the_store(application)
    print("\nall overlay layout tests passed")
