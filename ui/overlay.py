"""The always-on-top overlay bar."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

from config import SettingsStore
from layout import normalize_layout
from metrics import Snapshot
from winapi import apply_overlay_styles, raise_to_top
from . import theme

ARROW_DOWN = "\u2193"
ARROW_UP = "\u2191"


@dataclass
class _Text:
    text: str
    color: QColor
    font: QFont
    rise: float = 0.0
    width: float = 0.0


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
        self._font_cache: dict[tuple, QFont] = {}
        self._metrics_cache: dict[tuple, QFontMetricsF] = {}
        self._advance_cache: dict[tuple, float] = {}
        self._color_cache: dict[tuple, QColor] = {}
        self._named_colors: dict[str, QColor] = {}
        self._pen_cache: dict[tuple, QPen] = {}
        self._shadow_pen = QPen(QColor(0, 0, 0, 170))
        self._core_track = QColor(255, 255, 255, 28)
        self._signature: tuple | None = None
        self._layout_key: int | None = None
        self._layout_blocks: list = []
        self._laid_out = False
        self._frame_stamp: tuple | None = None
        self._fps_row_height = 0.0
        self._core_row_height = 0.0

        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
            | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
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
        if showing:
            self._topmost_timer.start()
        else:
            self._topmost_timer.stop()
        self.visibility_changed.emit(showing)

    def set_snapshot(self, snapshot: Snapshot) -> None:
        self._snapshot = snapshot
        if (
            self._laid_out
            and self.isVisible()
            and self._should_show()
            and self._frame_key() == self._frame_stamp
        ):
            self._reposition()
            return
        self.refresh()

    def refresh(self) -> None:
        if not self._should_show():
            self._laid_out = False
            self._frame_stamp = None
            if self.isVisible():
                self.hide()
            self._notify_visibility(False)
            return

        self._items, width, height = self._fit_to_screen()
        resized = (width, height) != (self.width(), self.height())
        if resized:
            self.resize(int(width), int(height))
        self._reposition()
        # Same glyphs and same graph pixels: leave the existing frame on screen.
        signature = self._visual_signature(self._items)
        self._laid_out = True
        self._frame_stamp = self._frame_key()
        if not resized and signature == self._signature and self.isVisible():
            self._notify_visibility(True)
            return
        self._signature = signature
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
        x, y = anchors.get(settings.position, anchors["top-right"])
        ix, iy = int(x), int(y)
        if self.x() != ix or self.y() != iy:
            self.move(ix, iy)

    # -- layout ---------------------------------------------------------------
    def _font(self, family: str, pixels: int, weight: QFont.Weight) -> QFont:
        key = (family, pixels, int(weight))
        font = self._font_cache.get(key)
        if font is None:
            if len(self._font_cache) > 128:
                self._font_cache.clear()
                self._metrics_cache.clear()
            font = QFont(family)
            font.setPixelSize(pixels)
            font.setWeight(weight)
            self._font_cache[key] = font
        return font

    def _metrics_for(self, font: QFont) -> QFontMetricsF:
        key = (font.family(), font.pixelSize(), int(font.weight()))
        metrics = self._metrics_cache.get(key)
        if metrics is None:
            metrics = QFontMetricsF(font)
            self._metrics_cache[key] = metrics
        return metrics

    def _advance(self, font: QFont, text: str) -> float:
        key = (font.family(), font.pixelSize(), int(font.weight()), text)
        width = self._advance_cache.get(key)
        if width is None:
            metrics = self._metrics_for(font)
            # horizontalAdvance is a hair short of what drawText paints, so the
            # next glyph was starting inside this one. Keep the wider measure,
            # plus a pixel for the drop shadow.
            width = max(metrics.horizontalAdvance(text), metrics.boundingRect(text).width()) + 1.5
            if len(self._advance_cache) > 600:
                self._advance_cache.clear()
            self._advance_cache[key] = width
        return width

    def _tint(self, color: QColor) -> QColor:
        contrast = self._store.values.text_contrast
        key = (color.rgba(), contrast)
        tinted = self._color_cache.get(key)
        if tinted is None:
            tinted = theme.adjust(color, contrast)
            self._color_cache[key] = tinted
        return tinted

    def _parse_color(self, spec: str) -> QColor:
        color = self._named_colors.get(spec)
        if color is None:
            color = QColor(spec)
            self._named_colors[spec] = color
        return color

    def _pen(self, color: QColor, width: float) -> QPen:
        key = (color.rgba(), width)
        pen = self._pen_cache.get(key)
        if pen is None:
            if len(self._pen_cache) > 48:
                self._pen_cache.clear()
            pen = QPen(color, width)
            self._pen_cache[key] = pen
        return pen

    def _blocks(self) -> list:
        layout = self._store.values.metric_layout
        key = id(layout)
        if key != self._layout_key:
            self._layout_key = key
            self._layout_blocks = normalize_layout(layout)
        return self._layout_blocks

    def _fonts(self, family: str | None = None, size: int | None = None) -> dict[str, QFont]:
        scale = self._scale()
        family = family or "Segoe UI"
        base = size or 13
        ratio = (base / 13.0) * scale

        def make(pixels: int, weight: QFont.Weight) -> QFont:
            return self._font(family, max(6, int(round(pixels * ratio))), weight)

        return {
            "label": make(13, QFont.Bold),
            "value": make(13, QFont.Medium),
            "dim": make(12, QFont.Medium),
            "unit": make(8, QFont.Bold),
            "tiny": make(7, QFont.Bold),
            "single": make(16, QFont.Bold),
        }

    def _build_items(self) -> list:
        settings = self._store.values
        snapshot = self._snapshot
        scale = self._scale()
        gap = 7.0 * scale
        items: list = []

        def tint(color: QColor) -> QColor:
            return self._tint(color)

        def number(value: float | None, digits: int = 0) -> str:
            return "--" if value is None else f"{value:.{digits}f}"

        def tools_for(block: dict):
            fonts = self._fonts(block.get("font_family"), int(block.get("font_size") or 13))
            label_color = self._parse_color(block.get("color") or "#ffffff")

            def text(value: str, color: QColor, font_key: str = "value", rise: float = 0.0) -> _Text:
                font = fonts[font_key]
                return _Text(value, tint(color), font, rise, self._advance(font, value))

            def unit(value: str) -> list:
                font = fonts["unit"]
                return [
                    _Gap(2.5 * scale),
                    _Text(value, tint(theme.VALUE_DIM), font, 3.5 * scale, self._advance(font, value)),
                    _Gap(3.0 * scale),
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
                items.append(_Gap(gap * 0.55))
                items.append(text("/", theme.VALUE_DIM))
                items.append(_Gap(gap * 0.55))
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
                items.append(_Gap(gap * 0.55))
                items.append(text("/", theme.VALUE_DIM))
                items.append(_Gap(gap * 0.55))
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
                items.append(_Gap(gap * 0.55))
                items.append(text("/", theme.VALUE_DIM))
                items.append(_Gap(gap * 0.55))
                items.append(text(number(snapshot.gpu_vram_total_mb, 1), theme.VALUE))
                items.extend(unit("MB"))
                return

            if metric_id == "ram":
                items.append(text("RAM", label_color, "label"))
                items.append(_Gap(gap))
                items.append(text(number(snapshot.ram_used_gb, 1), theme.VALUE))
                items.append(_Gap(gap * 0.55))
                items.append(text("/", theme.VALUE_DIM))
                items.append(_Gap(gap * 0.55))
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

        for block in self._blocks():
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
            return item.width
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
                tallest = max(tallest, self._metrics_for(item.font).height())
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

    def _visual_signature(self, items: list) -> tuple:
        """Pixel identity of the bar. Sub-pixel noise does not count as a change."""
        settings = self._store.values
        parts: list = [round(self._fit_scale, 5), settings.background_opacity, settings.text_contrast]
        for row in self._rows(items):
            _width, tallest = self._row_metrics(row)
            for item in row:
                if isinstance(item, _Text):
                    parts.append(
                        (item.text, item.color.rgba(), item.font.pixelSize(), int(item.font.weight()), item.rise)
                    )
                elif isinstance(item, _FpsGraph):
                    self._fps_row_height = tallest
                    parts.append(self._fps_pixels(tallest))
                elif isinstance(item, _CoreGraph):
                    self._core_row_height = tallest
                    parts.append(self._core_pixels(tallest))
                elif isinstance(item, _Gap):
                    parts.append(item.width)
                else:
                    parts.append("|")
        return tuple(parts)

    def _fps_pixels(self, height: float) -> tuple:
        history = self._snapshot.fps_history or []
        if len(history) < 2:
            return (len(history),)
        low = min(history)
        high = max(history)
        if high - low < 5:
            low, high = low - 2.5, high + 2.5
        span = max(high - low, 1e-6)
        usable = max(height - 2.0, 1.0)
        average = sum(history) / len(history)
        threshold = average * 0.6
        ys = tuple(int(round((value - low) / span * usable * 8.0)) for value in history)
        spikes = tuple(index for index, value in enumerate(history) if value < threshold)
        return (f"{high:.0f}", f"{low:.0f}", ys, spikes)

    def _core_pixels(self, height: float) -> tuple:
        cores = self._snapshot.cpu_cores or []
        if not cores or height <= 0:
            return ()
        return tuple(
            int(round(max(1.0, height * min(max(load, 0.0), 100.0) / 100.0) * 8.0)) for load in cores
        )

    def _frame_key(self) -> tuple | None:
        """Cheap identity of the visible readings. Equal keys draw the same pixels."""
        if not self._laid_out:
            return None
        settings = self._store.values
        snapshot = self._snapshot
        parts: list = []

        def number(value: float | None, digits: int = 0) -> str:
            return "--" if value is None else f"{value:.{digits}f}"

        for block in self._blocks():
            enabled = block.get("enabled", True)
            if enabled is not None and not enabled:
                continue
            metric_id = block["id"]
            if metric_id == "fps":
                parts.append((number(snapshot.fps), number(snapshot.fps_min), number(snapshot.fps_max)))
                if settings.show_fps_graph:
                    parts.append(self._fps_pixels(self._fps_row_height))
            elif metric_id == "cpu":
                parts.append(
                    (
                        number(snapshot.cpu_total),
                        number(snapshot.cpu_effective_peak),
                        number(snapshot.cpu_ghz, 2),
                        number(snapshot.cpu_ghz_peak, 2),
                    )
                )
                if settings.show_core_graph:
                    parts.append(self._core_pixels(self._core_row_height))
                if settings.kernel_metrics:
                    parts.append(number(snapshot.cpu_temp))
            elif metric_id == "gpu":
                gpu = [number(snapshot.gpu_util), number(snapshot.gpu_vram_used_mb, 1), number(snapshot.gpu_vram_total_mb, 1)]
                if settings.show_gpu_temp:
                    gpu.append(number(snapshot.gpu_temp))
                parts.append(tuple(gpu))
            elif metric_id == "ram":
                parts.append((number(snapshot.ram_used_gb, 1), number(snapshot.ram_total_gb, 1)))
            elif metric_id == "disk":
                parts.append((number(snapshot.disk_read_mb_s, 1), number(snapshot.disk_write_mb_s, 1)))
            elif metric_id == "net":
                parts.append((number(snapshot.net_down_mbps, 1), number(snapshot.net_up_mbps, 1)))
            elif metric_id == "app":
                parts.append((self._app_label(snapshot), number(snapshot.app_cpu), number(snapshot.app_ram_mb)))
            elif metric_id == "clock":
                parts.append(datetime.now().strftime("%H:%M"))
        return tuple(parts)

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
            value_metrics = self._metrics_for(value_font)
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
        painter.setPen(self._shadow_pen)
        painter.drawText(QPointF(x + 1, baseline + 1), item.text)
        painter.setPen(item.color)
        painter.drawText(QPointF(x, baseline), item.text)

    def _draw_separator(self, painter: QPainter, x: float, top: float, bottom: float) -> None:
        color = self._tint(theme.SEPARATOR)
        painter.setPen(self._pen(color, max(1.0, round(self._scale()))))
        painter.drawLine(QPointF(x, top + 1), QPointF(x, bottom - 1))

    def _draw_fps_graph(self, painter: QPainter, rect: QRectF) -> None:
        scale = self._scale()
        painter.fillRect(rect, theme.GRAPH_BG)

        history = self._snapshot.fps_history or []
        tiny = self._fonts()["tiny"]
        label_width = self._advance(tiny, "0000") if history else 0.0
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

            pen_width = max(1.0, scale)
            spike_pen = self._pen(self._tint(theme.GRAPH_SPIKE), pen_width)
            for index, value in enumerate(history):
                if value < average * 0.6:
                    spike_x = plot.left() + index * step
                    painter.setPen(spike_pen)
                    painter.drawLine(QPointF(spike_x, plot.top() + 1), QPointF(spike_x, plot.bottom() - 1))

            painter.setPen(self._pen(self._tint(theme.GRAPH_LINE), pen_width))
            painter.drawPath(path)

            painter.setFont(tiny)
            painter.setPen(self._tint(theme.GRAPH_LABEL))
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
            painter.setPen(self._pen(self._tint(theme.GRAPH_LINE), max(1.0, scale)))
            painter.drawLine(
                QPointF(plot.left(), plot.center().y()), QPointF(plot.right(), plot.center().y())
            )

    def _draw_core_graph(self, painter: QPainter, rect: QRectF) -> None:
        cores = self._snapshot.cpu_cores or []
        if not cores:
            return
        scale = self._scale()
        bar = max(2.0, round(2.5 * scale))
        space = max(1.0, round(1.0 * scale))
        painter.setPen(Qt.NoPen)
        track = self._core_track
        for index, load in enumerate(cores):
            left = rect.left() + index * (bar + space)
            painter.fillRect(QRectF(left, rect.top(), bar, rect.height()), track)
            height = max(1.0, rect.height() * min(load, 100.0) / 100.0)
            painter.fillRect(
                QRectF(left, rect.bottom() - height, bar, height),
                self._tint(theme.core_color(load)),
            )
