"""Background thread that samples every provider and emits a `Snapshot`."""

from __future__ import annotations

import threading

import psutil
from PySide6.QtCore import QThread, Signal

from config import SettingsStore
from layout import normalize_layout
from winapi import foreground_window_info
from .cpu import CpuProvider
from .fps import FpsProvider
from .gpu import GpuProvider
from .snapshot import Snapshot
from .system_io import ForegroundProcessProvider, IoProvider
from .temperature import CpuTemperatureProvider

_GB = 1024 ** 3


class MetricsCollector(QThread):
    updated = Signal(object)
    sources = Signal(dict)

    def __init__(self, store: SettingsStore) -> None:
        super().__init__()
        self._store = store
        self._lock = threading.Lock()
        self._stopping = False
        self._reset_requested = False
        self._kernel_metrics = store.values.kernel_metrics
        self._layout_ref: list | None = None
        self._active: frozenset[str] = frozenset()
        self._sources: dict | None = None
        self._demand = True
        self._idle = False

    def request_reset(self) -> None:
        with self._lock:
            self._reset_requested = True

    def set_kernel_metrics(self, enabled: bool) -> None:
        with self._lock:
            self._kernel_metrics = enabled

    def set_demand(self, needed: bool) -> None:
        """Sample only while the bar or the settings window is actually open."""
        with self._lock:
            self._demand = needed

    def stop(self) -> None:
        with self._lock:
            self._stopping = True
        self.wait(2000)

    def _active_metrics(self) -> frozenset[str]:
        layout = self._store.values.metric_layout
        if layout is not self._layout_ref:
            self._layout_ref = layout
            self._active = frozenset(
                block["id"]
                for block in normalize_layout(layout)
                if block.get("enabled", True) is not False
            )
        return self._active

    def _emit_sources(self, fps: FpsProvider, gpu: GpuProvider, cpu: CpuProvider) -> None:
        payload = {
            "fps": fps.source,
            "fps_detail": fps.detail,
            "gpu": gpu.source,
            "cores": cpu.core_count,
            "base_ghz": cpu.base_ghz,
        }
        if payload != self._sources:
            self._sources = payload
            self.sources.emit(payload)

    def run(self) -> None:
        cpu = CpuProvider()
        gpu = GpuProvider()
        fps = FpsProvider(self._store.values.presentmon_path)
        temperature = CpuTemperatureProvider(port=self._store.values.lhm_port)
        io = IoProvider()
        foreground = ForegroundProcessProvider()

        active = self._active_metrics()
        with self._lock:
            demand = self._demand
        if demand and "cpu" in active:
            cpu.ensure()
        if demand and "gpu" in active:
            gpu.ensure()
        if demand:
            fps.set_active("fps" in active)
            temperature.set_enabled(self._kernel_metrics and "cpu" in active)
        self._idle = not demand
        self._emit_sources(fps, gpu, cpu)

        try:
            while True:
                with self._lock:
                    if self._stopping:
                        break
                    reset = self._reset_requested
                    self._reset_requested = False
                    kernel_metrics = self._kernel_metrics
                    demand = self._demand

                if not demand:
                    if not self._idle:
                        self._idle = True
                        fps.set_active(False)
                        temperature.set_enabled(False)
                    self.msleep(200)
                    continue

                active = self._active_metrics()
                if self._idle:
                    # One real interval after the pause, so the first CPU figure
                    # is not the average of the whole time the bar was hidden.
                    self._idle = False
                    if "cpu" in active:
                        cpu.discard_interval()
                    if "gpu" in active:
                        gpu.ensure()
                    fps.set_active("fps" in active)
                    temperature.set_enabled(kernel_metrics and "cpu" in active)
                    self.msleep(max(100, int(self._store.values.update_interval_ms)))
                    continue

                if reset:
                    cpu.reset_peaks()
                    fps.reset_peaks()
                want_temp = kernel_metrics and "cpu" in active
                temperature.set_enabled(want_temp)
                fps.set_active("fps" in active)

                snapshot = Snapshot()
                if "cpu" in active:
                    _apply(snapshot, cpu.read())
                if "gpu" in active:
                    _apply(snapshot, gpu.read(temperature=self._store.values.show_gpu_temp))
                if "fps" in active:
                    _apply(snapshot, fps.read())
                if want_temp:
                    _apply(snapshot, temperature.read())
                if "ram" in active:
                    memory = psutil.virtual_memory()
                    snapshot.ram_used_gb = (memory.total - memory.available) / _GB
                    snapshot.ram_total_gb = memory.total / _GB
                    snapshot.ram_percent = memory.percent
                if "disk" in active or "net" in active:
                    _apply(snapshot, io.read(disk="disk" in active, net="net" in active))
                if "app" in active:
                    name, pid, fullscreen = foreground_window_info()
                    snapshot.foreground_exe = name
                    snapshot.foreground_pid = pid
                    snapshot.foreground_fullscreen = fullscreen
                    _apply(snapshot, foreground.read(pid, name))

                self._emit_sources(fps, gpu, cpu)
                self.updated.emit(snapshot)
                self.msleep(max(100, int(self._store.values.update_interval_ms)))
        finally:
            fps.close()
            gpu.close()
            cpu.close()
            temperature.close()


def _apply(snapshot: Snapshot, values: dict) -> None:
    for key, value in values.items():
        setattr(snapshot, key, value)
