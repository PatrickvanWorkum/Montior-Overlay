"""The always-on-top overlay bar."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

from ..config import SettingsStore
from ..metrics import Snapshot
from ..winapi import apply_overlay_styles, raise_to_top
from . import theme

ARROW_DOWN = "\u2193"
ARROW_UP = "\u2191"


@dataclass
class _Text:
    text: str
    color: QColor
    font: QFont
    rise: float = 0.0


@dataclass
class _Separator:
    pass


@dataclass
class _FpsGraph:
    pass


@dataclass
class _CoreGraph:
    pass


@dataclass
class _Gap:
    width: float


@dataclass
class _Break:
    """Forces the following metrics onto the next row."""

    pass


class OverlayWindow(QWidget):
    """The bar itself. `visibility_changed` is true while the bar is on screen."""

    visibility_changed = Signal(bool)

    def __init__(self, store: SettingsStore) -> None:
        super().__init__(None)
        self._store = store
        self._snapshot = Snapshot()
        self._items: list = []
        self._manually_hidden = False
        self._corner = "top-right"
        self._last_shown: bool | None = None
        self._fit_scale = 1.0

        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
            | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.NoFocus)

        self._topmost_timer = QTimer(self)
        self._topmost_timer.setInterval(1500)
        self._topmost_timer.timeout.connect(self._reassert_topmost)

        store.changed.connect(lambda _name: self.refresh())

    # -- lifecycle ------------------------------------------------------------
    def start(self) -> None:
        self.refresh()
        self._topmost_timer.start()

    def toggle_overlay(self) -> None:
        self.set_overlay_on(not self._should_show())

    def set_overlay_on(self, on: bool) -> None:
        """Show or hide the bar without forgetting which corner it uses."""
        self._manually_hidden = not on
        if on and self._store.values.position == "off":
            self._store.set("position", self._corner)
            return
        self.refresh()

    def _reassert_topmost(self) -> None:
        if self.isVisible():
            raise_to_top(self.winId())

    def _should_show(self) -> bool:
        settings = self._store.values
        if settings.position != "off":
            self._corner = settings.position
        return settings.position != "off" and not self._manually_hidden

    def _notify_visibility(self, showing: bool) -> None:
        if showing == self._last_shown:
            return
        self._last_shown = showing
        self.visibility_changed.emit(showing)

    def set_snapshot(self, snapshot: Snapshot) -> None:
        self._snapshot = snapshot
        self.refresh()

    def refresh(self) -> None:
        if not self._should_show():
            if self.isVisible():
                self.hide()
            self._notify_visibility(False)
            return

        self._items, width, height = self._fit_to_screen()
        if (width, height) != (self.width(), self.height()):
            self.resize(int(width), int(height))
        self._reposition()
        if not self.isVisible():
            self.show()
            apply_overlay_styles(self.winId(), True)
            raise_to_top(self.winId())
        self.update()
        self._notify_visibility(True)

    def _scale(self) -> float:
        return self._store.values.text_scale * self._fit_scale

    def _available_width(self) -> float:
        screens = QApplication.screens()
        if not screens:
            return 1920.0
        settings = self._store.values
        screen = screens[min(settings.screen_index, len(screens) - 1)]
        return float(screen.geometry().width() - settings.margin_x * 2)

    def _fit_to_screen(self) -> tuple[list, float, float]:
        """Shrink the text until the bar fits, rather than running off the screen."""
        available = self._available_width()
        self._fit_scale = 1.0
        while True:
            items = self._build_items()
            width, height = self._measure(items)
            if width <= available or self._fit_scale <= 0.4:
                return items, width, height
            self._fit_scale = max(0.4, self._fit_scale * 0.93)

    def _reposition(self) -> None:
        settings = self._store.values
        screens = QApplication.screens()
        if not screens:
            return
        screen = screens[min(settings.screen_index, len(screens) - 1)]
        area = screen.geometry()
        left = area.left() + settings.margin_x
        right = area.right() - self.width() - settings.margin_x + 1
        top = area.top() + settings.margin_y
        bottom = area.bottom() - self.height() - settings.margin_y + 1
        anchors = {
            "top-left": (left, top),
            "top-right": (right, top),
            "bottom-left": (left, bottom),
            "bottom-right": (right, bottom),
        }
        self.move(*anchors.get(settings.position, anchors["top-right"]))

    # -- layout ---------------------------------------------------------------
    def _fonts(self, family: str | None = None, size: int | None = None) -> dict[str, QFont]:
        scale = self._scale()
        family = family or "Segoe UI"
        base = size or 13
        ratio = (base / 13.0) * scale

        def make(pixels: int, weight: QFont.Weight) -> QFont:
            font = QFont(family)
            font.setPixelSize(max(6, int(round(pixels * ratio))))
            font.setWeight(weight)
            return font

        return {
            "label": make(13, QFont.Bold),
            "value": make(13, QFont.Medium),
            "dim": make(12, QFont.Medium),
            "unit": make(8, QFont.Bold),
            "tiny": make(7, QFont.Bold),
            "single": make(16, QFont.Bold),
        }

    def _build_items(self) -> list:
        from datetime import datetime

        from ..layout import normalize_layout

        settings = self._store.values
        snapshot = self._snapshot
        contrast = settings.text_contrast
        scale = self._scale()
        gap = 4.0 * scale
        items: list = []

        def tint(color: QColor) -> QColor:
            return theme.adjust(color, contrast)

        def number(value: float | None, digits: int = 0) -> str:
            return "--" if value is None else f"{value:.{digits}f}"

        def tools_for(block: dict):
            fonts = self._fonts(block.get("font_family"), int(block.get("font_size") or 13))
            label_color = QColor(block.get("color") or "#ffffff")

            def text(value: str, color: QColor, font_key: str = "value", rise: float = 0.0) -> _Text:
                return _Text(value, tint(color), fonts[font_key], rise)

            def unit(value: str) -> list:
                return [
                    _Gap(1.5 * scale),
                    _Text(value, tint(theme.VALUE_DIM), fonts["unit"], 3.5 * scale),
                ]

            return fonts, label_color, text, unit

        def append_block(block: dict) -> None:
            enabled = block.get("enabled", True)
            if enabled is not None and not enabled:
                return
            metric_id = block["id"]
            fonts, label_color, text, unit = tools_for(block)
            already = any(not isinstance(item, _Break) for item in items)
            if block.get("new_line") and already:
                items.append(_Break())
            elif already:
                items.append(_Gap(gap))
                items.append(_Separator())
                items.append(_Gap(gap))

            if metric_id == "fps":
                items.append(text("FPS", label_color, "label"))
                items.append(_Gap(2.0 * scale))
                items.append(text(number(snapshot.fps), theme.VALUE))
                items.append(_Gap(gap * 1.5))
                items.append(text(f"{ARROW_DOWN}{number(snapshot.fps_min)}", theme.VALUE_DIM, "dim"))
                items.append(_Gap(gap))
                items.append(text(f"{ARROW_UP}{number(snapshot.fps_max)}", theme.VALUE_DIM, "dim"))
                if settings.show_fps_graph:
                    items.append(_Gap(gap))
                    items.append(_Separator())
                    items.append(_Gap(gap))
                    items.append(_FpsGraph())
                return

            if metric_id == "cpu":
                items.append(text("CPU", label_color, "label"))
                items.append(_Gap(gap))
                items.append(text(f"{number(snapshot.cpu_total)}%", theme.VALUE))
                items.append(text("/", theme.VALUE_DIM))
                items.append(text(f"{ARROW_UP}{number(snapshot.cpu_effective_peak)}%", theme.VALUE))
                if settings.show_core_graph:
                    items.append(_Gap(gap))
                    items.append(_CoreGraph())
                if settings.kernel_metrics:
                    items.append(_Gap(gap * 1.5))
                    items.append(text(number(snapshot.cpu_temp), theme.VALUE))
                    items.extend(unit("\u00b0C"))
                items.append(_Gap(gap * 1.5))
                items.append(text(number(snapshot.cpu_ghz, 2), theme.VALUE))
                items.append(text("/", theme.VALUE_DIM))
                items.append(text(f"{ARROW_UP}{number(snapshot.cpu_ghz_peak, 2)}", theme.VALUE))
                items.extend(unit("GHz"))
                return

            if metric_id == "gpu":
                items.append(text("GPU", label_color, "label"))
                items.append(_Gap(gap))
                items.append(text(f"{number(snapshot.gpu_util)}%", theme.VALUE))
                if settings.show_gpu_temp:
                    items.append(_Gap(gap * 1.5))
                    items.append(text(number(snapshot.gpu_temp), theme.VALUE))
                    items.extend(unit("\u00b0C"))
                items.append(_Gap(gap * 1.5))
                items.append(text(number(snapshot.gpu_vram_used_mb, 1), theme.VRAM_USED))
                items.append(text("/", theme.VALUE_DIM))
                items.append(text(number(snapshot.gpu_vram_total_mb, 1), theme.VALUE))
                items.extend(unit("MB"))
                return

            if metric_id == "ram":
                items.append(text("RAM", label_color, "label"))
                items.append(_Gap(gap))
                items.append(text(number(snapshot.ram_used_gb, 1), theme.VALUE))
                items.append(text("/", theme.VALUE_DIM))
                items.append(text(number(snapshot.ram_total_gb, 1), theme.VALUE))
                items.extend(unit("GB"))
                return

            if metric_id == "disk":
                items.append(text("DISK", label_color, "label"))
                items.append(_Gap(gap))
                items.append(text(f"{ARROW_DOWN}{number(snapshot.disk_read_mb_s, 1)}", theme.VALUE))
                items.append(_Gap(gap))
                items.append(text(f"{ARROW_UP}{number(snapshot.disk_write_mb_s, 1)}", theme.VALUE))
                items.extend(unit("MB/s"))
                return

            if metric_id == "net":
                items.append(text("NET", label_color, "label"))
                items.append(_Gap(gap))
                items.append(text(f"{ARROW_DOWN}{number(snapshot.net_down_mbps, 1)}", theme.VALUE))
                items.append(_Gap(gap))
                items.append(text(f"{ARROW_UP}{number(snapshot.net_up_mbps, 1)}", theme.VALUE))
                items.extend(unit("Mbps"))
                return

            if metric_id == "app":
                items.append(text("APP", label_color, "label"))
                items.append(_Gap(gap))
                items.append(text(self._app_label(snapshot), theme.VALUE_DIM, "dim"))
                items.append(_Gap(gap))
                items.append(text(f"{number(snapshot.app_cpu)}%", theme.VALUE))
                items.append(_Gap(gap))
                items.append(text(number(snapshot.app_ram_mb), theme.VALUE))
                items.extend(unit("MB"))
                return

            if metric_id == "clock":
                items.append(text("TIME", label_color, "label"))
                items.append(_Gap(gap))
                items.append(text(datetime.now().strftime("%H:%M"), theme.VALUE))

        for block in normalize_layout(settings.metric_layout):
            append_block(block)
        return items

    @staticmethod
    def _app_label(snapshot: Snapshot) -> str:
        name = snapshot.app_name or snapshot.foreground_exe
        if not name:
            return "--"
        stem = name[:-4] if name.lower().endswith(".exe") else name
        return stem[:16]

    def _graph_width(self) -> float:
        return 86.0 * self._scale()

    def _core_graph_width(self) -> float:
        scale = self._scale()
        cores = max(1, len(self._snapshot.cpu_cores))
        bar = max(2.0, round(2.5 * scale))
        space = max(1.0, round(1.0 * scale))
        return cores * (bar + space)

    def _item_width(self, item) -> float:
        if isinstance(item, _Text):
            return QFontMetricsF(item.font).horizontalAdvance(item.text)
        if isinstance(item, _Gap):
            return item.width
        if isinstance(item, _Separator):
            return max(1.0, round(self._scale()))
        if isinstance(item, _FpsGraph):
            return self._graph_width()
        if isinstance(item, _CoreGraph):
            return self._core_graph_width()
        return 0.0

    def _rows(self, items: list) -> list[list]:
        rows: list[list] = [[]]
        for item in items:
            if isinstance(item, _Break):
                rows.append([])
            else:
                rows[-1].append(item)
        return [row for row in rows if row]

    def _row_metrics(self, row: list) -> tuple[float, float]:
        scale = self._scale()
        tallest = 0.0
        for item in row:
            if isinstance(item, _Text):
                tallest = max(tallest, QFontMetricsF(item.font).height())
        if tallest == 0.0:
            tallest = 14.0 * scale
        width = sum(self._item_width(item) for item in row)
        return width, tallest

    def _measure(self, items: list) -> tuple[float, float]:
        scale = self._scale()
        pad_x = round(5 * scale)
        pad_y = round(2 * scale)
        row_gap = round(3 * scale)
        rows = self._rows(items) or [[]]
        widths = []
        height = pad_y * 2
        for index, row in enumerate(rows):
            width, tallest = self._row_metrics(row)
            widths.append(width)
            height += tallest
            if index:
                height += row_gap
        return max(max(widths, default=0.0) + pad_x * 2, 20.0), max(height, 12.0)

    # -- painting -------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        settings = self._store.values
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)

        background = QColor(theme.OVERLAY_BG)
        background.setAlphaF(settings.background_opacity)
        painter.fillRect(self.rect(), background)

        scale = self._scale()
        pad_x = round(5 * scale)
        pad_y = round(2 * scale)
        row_gap = round(3 * scale)
        y = float(pad_y)
        for row in self._rows(self._items):
            _width, tallest = self._row_metrics(row)
            content_top = y
            content_bottom = y + tallest
            value_font = next((item.font for item in row if isinstance(item, _Text)), self._fonts()["value"])
            value_metrics = QFontMetricsF(value_font)
            baseline = content_top + (
                content_bottom - content_top + value_metrics.ascent() - value_metrics.descent()
            ) / 2
            x = float(pad_x)
            for item in row:
                width = self._item_width(item)
                if isinstance(item, _Text):
                    self._draw_text(painter, item, x, baseline - item.rise)
                elif isinstance(item, _Separator):
                    self._draw_separator(painter, x, content_top, content_bottom)
                elif isinstance(item, _FpsGraph):
                    self._draw_fps_graph(
                        painter, QRectF(x, content_top, width, content_bottom - content_top)
                    )
                elif isinstance(item, _CoreGraph):
                    self._draw_core_graph(
                        painter, QRectF(x, content_top, width, content_bottom - content_top)
                    )
                x += width
            y = content_bottom + row_gap

    def _draw_text(self, painter: QPainter, item: _Text, x: float, baseline: float) -> None:
        painter.setFont(item.font)
        shadow = QColor(0, 0, 0, 170)
        painter.setPen(shadow)
        painter.drawText(QPointF(x + 1, baseline + 1), item.text)
        painter.setPen(item.color)
        painter.drawText(QPointF(x, baseline), item.text)

    def _draw_separator(self, painter: QPainter, x: float, top: float, bottom: float) -> None:
        color = theme.adjust(theme.SEPARATOR, self._store.values.text_contrast)
        painter.setPen(QPen(color, max(1.0, round(self._scale()))))
        painter.drawLine(QPointF(x, top + 1), QPointF(x, bottom - 1))

    def _draw_fps_graph(self, painter: QPainter, rect: QRectF) -> None:
        contrast = self._store.values.text_contrast
        scale = self._scale()
        painter.fillRect(rect, theme.GRAPH_BG)

        history = self._snapshot.fps_history or []
        tiny = self._fonts()["tiny"]
        tiny_metrics = QFontMetricsF(tiny)
        label_width = tiny_metrics.horizontalAdvance("0000") if history else 0.0
        plot = QRectF(rect.left(), rect.top(), max(4.0, rect.width() - label_width - 2 * scale), rect.height())

        if len(history) >= 2:
            low = min(history)
            high = max(history)
            if high - low < 5:
                low, high = low - 2.5, high + 2.5
            span = max(high - low, 1e-6)
            average = sum(history) / len(history)

            path = QPainterPath()
            step = plot.width() / max(1, len(history) - 1)
            for index, value in enumerate(history):
                point = QPointF(
                    plot.left() + index * step,
                    plot.bottom() - (value - low) / span * (plot.height() - 2) - 1,
                )
                if index == 0:
                    path.moveTo(point)
                else:
                    path.lineTo(point)

            spike_pen = QPen(theme.adjust(theme.GRAPH_SPIKE, contrast), max(1.0, scale))
            for index, value in enumerate(history):
                if value < average * 0.6:
                    spike_x = plot.left() + index * step
                    painter.setPen(spike_pen)
                    painter.drawLine(QPointF(spike_x, plot.top() + 1), QPointF(spike_x, plot.bottom() - 1))

            painter.setPen(QPen(theme.adjust(theme.GRAPH_LINE, contrast), max(1.0, scale)))
            painter.drawPath(path)

            painter.setFont(tiny)
            painter.setPen(theme.adjust(theme.GRAPH_LABEL, contrast))
            label_left = rect.right() - label_width
            half = rect.height() / 2
            painter.drawText(
                QRectF(label_left, rect.top(), label_width, half),
                Qt.AlignRight | Qt.AlignVCenter,
                f"{high:.0f}",
            )
            painter.drawText(
                QRectF(label_left, rect.top() + half, label_width, half),
                Qt.AlignRight | Qt.AlignVCenter,
                f"{low:.0f}",
            )
        else:
            painter.setPen(QPen(theme.adjust(theme.GRAPH_LINE, contrast), max(1.0, scale)))
            painter.drawLine(
                QPointF(plot.left(), plot.center().y()), QPointF(plot.right(), plot.center().y())
            )

    def _draw_core_graph(self, painter: QPainter, rect: QRectF) -> None:
        cores = self._snapshot.cpu_cores or []
        if not cores:
            return
        contrast = self._store.values.text_contrast
        scale = self._scale()
        bar = max(2.0, round(2.5 * scale))
        space = max(1.0, round(1.0 * scale))
        painter.setPen(Qt.NoPen)
        for index, load in enumerate(cores):
            left = rect.left() + index * (bar + space)
            painter.fillRect(QRectF(left, rect.top(), bar, rect.height()), QColor(255, 255, 255, 28))
            height = max(1.0, rect.height() * min(load, 100.0) / 100.0)
            painter.fillRect(
                QRectF(left, rect.bottom() - height, bar, height),
                theme.adjust(theme.core_color(load), contrast),
            )
