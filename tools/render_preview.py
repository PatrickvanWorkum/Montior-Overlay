"""Renders the overlay bar to a PNG with canned values, for quick visual checks.

Usage: .venv\\Scripts\\python.exe tools\\render_preview.py [output.png]
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtGui import QColor, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from config import DETAIL_LEVELS, SettingsStore  # noqa: E402
from metrics import Snapshot  # noqa: E402
from ui.overlay import OverlayWindow  # noqa: E402

SAMPLE = Snapshot(
    fps=60.0,
    fps_min=59.0,
    fps_max=60.0,
    fps_avg=59.6,
    fps_history=[60, 60, 59, 27, 60, 60, 60, 58, 60, 60, 59, 60, 60, 60, 59, 60] * 4,
    fps_source="PresentMon",
    cpu_total=82.0,
    cpu_effective_peak=112.0,
    cpu_cores=[41, 95, 62, 88, 30, 99, 54, 73, 12, 86, 67, 48],
    cpu_ghz=3.21,
    cpu_ghz_peak=3.22,
    cpu_temp=80.0,
    gpu_name="NVIDIA GeForce GTX 1660 Ti",
    gpu_util=15.0,
    gpu_vram_used_mb=927.0,
    gpu_vram_total_mb=6144.0,
    gpu_temp=54.0,
    ram_used_gb=27.1,
    ram_total_gb=31.8,
    disk_read_mb_s=12.4,
    disk_write_mb_s=3.1,
    net_down_mbps=48.6,
    net_up_mbps=1.9,
    app_name="game.exe",
    app_cpu=23.0,
    app_ram_mb=1842.0,
    foreground_exe="game.exe",
)


def main() -> int:
    output = Path(sys.argv[1] if len(sys.argv) > 1 else "preview.png")
    app = QApplication([])
    store = SettingsStore()
    store.values.position = "top-right"

    variants = [(name, False) for name in DETAIL_LEVELS]
    variants.append(("Full Details, plus the additional metrics", True))

    rows = []
    for index, (name, extras) in enumerate(variants):
        store.values.detail_level = min(index, len(DETAIL_LEVELS) - 1)
        for field in ("show_gpu_temp", "show_disk", "show_network", "show_app_usage"):
            setattr(store.values, field, extras)
        overlay = OverlayWindow(store)
        overlay._snapshot = SAMPLE
        overlay._items = overlay._build_items()
        width, height = overlay._measure(overlay._items)
        overlay.resize(int(width), int(height))
        pixmap = QPixmap(overlay.size())
        pixmap.fill(QColor(0, 0, 0, 0))
        overlay.render(pixmap)
        rows.append((name, pixmap))

    pad = 12
    label_height = 18
    total_width = max(pixmap.width() for _, pixmap in rows) + pad * 2
    total_height = sum(pixmap.height() + label_height + pad for _, pixmap in rows) + pad

    canvas = QPixmap(total_width, total_height)
    canvas.fill(QColor(40, 44, 52))
    painter = QPainter(canvas)
    y = pad
    for name, pixmap in rows:
        painter.setPen(QColor(170, 176, 186))
        painter.drawText(pad, y + 12, name)
        y += label_height
        painter.drawPixmap(pad, y, pixmap)
        y += pixmap.height() + pad
    painter.end()
    canvas.save(str(output))
    print(f"wrote {output} ({canvas.width()}x{canvas.height()})")

    from PySide6.QtWidgets import QScrollArea

    from ui.control import ControlWindow

    control = ControlWindow(store)
    control.ensurePolished()
    page = control.findChild(QScrollArea).widget()
    # The page has a stretch so a tall window would end in empty space.
    control.resize(660, max(480, page.sizeHint().height() + 4))
    control.ensurePolished()
    shot = QPixmap(control.size())
    shot.fill(QColor(30, 32, 36))
    control.render(shot)
    control_output = output.with_name(output.stem + "_control.png")
    shot.save(str(control_output))
    print(f"wrote {control_output} ({shot.width()}x{shot.height()})")
    del app
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
