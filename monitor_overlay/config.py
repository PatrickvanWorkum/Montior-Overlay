"""Persisted user settings for the overlay."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from .layout import default_layout, normalize_layout

POSITIONS: list[tuple[str, str]] = [
    ("off", "Off"),
    ("top-left", "Top-left"),
    ("top-right", "Top-right"),
    ("bottom-right", "Bottom-right"),
    ("bottom-left", "Bottom-left"),
]

DETAIL_LEVELS: list[str] = [
    "FPS Single Value",
    "FPS Details",
    "FPS Details, CPU & GPU Utilization",
    "FPS, CPU, GPU & RAM Full Details",
]

DETAIL_SINGLE, DETAIL_FPS, DETAIL_UTIL, DETAIL_FULL = range(4)


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "MonitorOverlay"


def config_path() -> Path:
    return config_dir() / "settings.json"


@dataclass
class Settings:
    # Mirrors of the Steam in-game overlay options.
    overlay_enabled: bool = True
    only_when_game_focused: bool = False
    click_through: bool = True
    position: str = "top-right"
    detail_level: int = DETAIL_FULL
    show_fps_graph: bool = True
    show_core_graph: bool = True
    kernel_metrics: bool = True
    text_scale: float = 1.0
    text_contrast: float = 1.0
    background_opacity: float = 0.85

    # Metrics Steam's monitor does not show at all.
    show_gpu_temp: bool = False
    show_disk: bool = False
    show_network: bool = False
    show_app_usage: bool = False

    # Extras that Steam hides but are useful for a standalone tool.
    update_interval_ms: int = 500
    screen_index: int = 0
    margin_x: int = 8
    margin_y: int = 8
    show_clock: bool = False
    metric_layout: list = field(default_factory=default_layout)
    lhm_port: int = 8085
    presentmon_path: str = ""
    start_with_windows: bool = False
    start_elevated: bool = False

    def clamped(self) -> "Settings":
        self.text_scale = min(max(self.text_scale, 0.6), 2.5)
        self.text_contrast = min(max(self.text_contrast, 0.2), 1.0)
        self.background_opacity = min(max(self.background_opacity, 0.0), 1.0)
        self.detail_level = min(max(self.detail_level, 0), len(DETAIL_LEVELS) - 1)
        self.update_interval_ms = min(max(self.update_interval_ms, 100), 2000)
        self.margin_x = min(max(int(self.margin_x), 0), 400)
        self.margin_y = min(max(int(self.margin_y), 0), 400)
        self.overlay_enabled = True
        self.click_through = True
        self.only_when_game_focused = False
        if self.position not in {key for key, _ in POSITIONS}:
            self.position = "top-right"
        self.metric_layout = normalize_layout(self.metric_layout)
        self._fill_metric_enabled()
        return self

    def _fill_metric_enabled(self) -> None:
        """Old saves had no per-metric tick. Infer it once from the detail level and toggles."""
        inferred = {
            "fps": True,
            "cpu": self.detail_level >= DETAIL_UTIL,
            "gpu": self.detail_level >= DETAIL_UTIL,
            "ram": self.detail_level >= DETAIL_FULL,
            "disk": bool(self.show_disk),
            "net": bool(self.show_network),
            "app": bool(self.show_app_usage),
            "clock": bool(self.show_clock),
        }
        for block in self.metric_layout:
            if block.get("enabled") is None:
                block["enabled"] = inferred.get(block["id"], True)


class SettingsStore(QObject):
    """Holds a `Settings` instance, notifies listeners and writes to disk."""

    changed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.values = self._load()

    def _load(self) -> Settings:
        path = config_path()
        settings = Settings()
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return settings
            known = {f.name for f in fields(Settings)}
            for key, value in raw.items():
                if key in known:
                    setattr(settings, key, value)
            # Older builds stored a single margin for both axes.
            if "margin" in raw and "margin_x" not in raw:
                try:
                    settings.margin_x = int(raw["margin"])
                    settings.margin_y = int(raw["margin"])
                except (TypeError, ValueError):
                    pass
        if not settings.metric_layout:
            settings.metric_layout = default_layout()
        return settings.clamped()

    def save(self) -> None:
        path = config_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(asdict(self.values), indent=2), encoding="utf-8")
        except OSError:
            pass

    def set(self, name: str, value) -> None:
        if getattr(self.values, name) == value:
            return
        setattr(self.values, name, value)
        self.values.clamped()
        self.save()
        self.changed.emit(name)

    def reset(self) -> None:
        self.values = Settings().clamped()
        self.save()
        self.changed.emit("*")
