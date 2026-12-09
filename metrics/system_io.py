"""Disk and network throughput, derived from counter deltas."""

from __future__ import annotations

import time

import psutil

_MB = 1024 * 1024


class IoProvider:
    """Counters are read only for metrics that are actually on the bar."""

    def __init__(self) -> None:
        self._disk_time = 0.0
        self._net_time = 0.0
        self._last_disk = None
        self._last_net = None

    def read(self, disk: bool = True, net: bool = True) -> dict:
        now = time.monotonic()
        data: dict[str, float] = {}
        if disk:
            self._read_disk(now, data)
        if net:
            self._read_net(now, data)
        return data

    def _read_disk(self, now: float, data: dict[str, float]) -> None:
        counters = psutil.disk_io_counters()
        elapsed = now - self._disk_time
        if counters is not None and self._last_disk is not None and 0 < elapsed <= 5:
            data["disk_read_mb_s"] = max(0.0, (counters.read_bytes - self._last_disk.read_bytes) / _MB / elapsed)
            data["disk_write_mb_s"] = max(0.0, (counters.write_bytes - self._last_disk.write_bytes) / _MB / elapsed)
        self._last_disk = counters
        self._disk_time = now

    def _read_net(self, now: float, data: dict[str, float]) -> None:
        counters = psutil.net_io_counters()
        elapsed = now - self._net_time
        if counters is not None and self._last_net is not None and 0 < elapsed <= 5:
            data["net_down_mbps"] = max(0.0, (counters.bytes_recv - self._last_net.bytes_recv) * 8 / 1e6 / elapsed)
            data["net_up_mbps"] = max(0.0, (counters.bytes_sent - self._last_net.bytes_sent) * 8 / 1e6 / elapsed)
        self._last_net = counters
        self._net_time = now


class ForegroundProcessProvider:
    """CPU and memory for whatever window is in focus."""

    def __init__(self) -> None:
        self._cores = psutil.cpu_count(logical=True) or 1
        self._tracked: dict[int, psutil.Process] = {}

    def read(self, pid: int, name: str) -> dict:
        if not pid:
            return {}
        process = self._tracked.get(pid)
        if process is None:
            try:
                process = psutil.Process(pid)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                return {"app_name": name}
            # Only one foreground process matters; drop whatever we watched before.
            self._tracked = {pid: process}
            process.cpu_percent()
            return {"app_name": name}

        try:
            # psutil reports a share of one core; scale to the whole package the way
            # Task Manager does.
            cpu = process.cpu_percent() / self._cores
            memory = process.memory_info().rss / _MB
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            self._tracked.pop(pid, None)
            return {"app_name": name}
        return {"app_name": name, "app_cpu": cpu, "app_ram_mb": memory}
