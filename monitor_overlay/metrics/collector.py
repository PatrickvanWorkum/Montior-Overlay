"""Background thread that samples every provider and emits a `Snapshot`."""

from __future__ import annotations

import threading

import psutil
from PySide6.QtCore import QThread, Signal

from ..config import SettingsStore
from ..winapi import foreground_window_info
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

    def request_reset(self) -> None:
        with self._lock:
            self._reset_requested = True

    def set_kernel_metrics(self, enabled: bool) -> None:
        with self._lock:
            self._kernel_metrics = enabled

    def stop(self) -> None:
        with self._lock:
            self._stopping = True
        self.wait(2000)

    def run(self) -> None:
        cpu = CpuProvider()
        gpu = GpuProvider()
        fps = FpsProvider(self._store.values.presentmon_path)
        temperature = CpuTemperatureProvider(port=self._store.values.lhm_port)
        io = IoProvider()
        foreground = ForegroundProcessProvider()
        temperature.set_enabled(self._kernel_metrics)

        self.sources.emit(
            {
                "fps": fps.source,
                "fps_detail": fps.detail,
                "gpu": gpu.source,
                "cores": cpu.core_count,
                "base_ghz": cpu.base_ghz,
            }
        )

        try:
            while True:
                with self._lock:
                    if self._stopping:
                        break
                    reset = self._reset_requested
                    self._reset_requested = False
                    kernel_metrics = self._kernel_metrics

                if reset:
                    cpu.reset_peaks()
                    fps.reset_peaks()
                temperature.set_enabled(kernel_metrics)

                snapshot = Snapshot()
                for source in (cpu.read(), gpu.read(), fps.read(), temperature.read(), io.read()):
                    for key, value in source.items():
                        setattr(snapshot, key, value)

                memory = psutil.virtual_memory()
                snapshot.ram_used_gb = (memory.total - memory.available) / _GB
                snapshot.ram_total_gb = memory.total / _GB
                snapshot.ram_percent = memory.percent

                name, pid, fullscreen = foreground_window_info()
                snapshot.foreground_exe = name
                snapshot.foreground_pid = pid
                snapshot.foreground_fullscreen = fullscreen
                for key, value in foreground.read(pid, name).items():
                    setattr(snapshot, key, value)

                self.updated.emit(snapshot)
                self.msleep(max(100, int(self._store.values.update_interval_ms)))
        finally:
            fps.close()
            gpu.close()
            cpu.close()
            temperature.close()
