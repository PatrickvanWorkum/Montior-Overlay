"""Generates assets/icon.ico from the same bar motif as the tray icon."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

BARS = [(0.34, QColor(92, 219, 92)), (0.62, QColor(237, 233, 123)), (0.86, QColor(255, 123, 138))]


def draw(size: int) -> QImage:
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setPen(Qt.NoPen)

    radius = size * 0.18
    painter.setBrush(QColor(16, 17, 20, 235))
    painter.drawRoundedRect(QRectF(0, 0, size, size), radius, radius)

    margin = size * 0.17
    usable = size - margin * 2
    bar_width = usable / (len(BARS) * 2 - 1)
    for index, (height_fraction, color) in enumerate(BARS):
        height = usable * height_fraction
        painter.setBrush(color)
        painter.drawRect(
            QRectF(
                margin + index * bar_width * 2,
                size - margin - height,
                bar_width,
                height,
            )
        )
    painter.end()
    return image


def main() -> int:
    app = QApplication([])
    output = Path(__file__).resolve().parents[1] / "assets" / "icon.ico"
    output.parent.mkdir(parents=True, exist_ok=True)

    # Qt writes a single image per file, so build the largest and let Windows scale.
    largest = draw(256)
    if not largest.save(str(output), "ICO"):
        print("ICO writer unavailable; wrote PNG instead")
        output = output.with_suffix(".png")
        largest.save(str(output), "PNG")
    print(f"wrote {output}")
    del app
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
