"""Disk and network throughput, derived from counter deltas."""

from __future__ import annotations

import time

import psutil

_MB = 1024 * 1024


class IoProvider:
    def __init__(self) -> None:
        self._last_time = time.monotonic()
        self._last_disk = psutil.disk_io_counters()
        self._last_net = psutil.net_io_counters()

    def read(self) -> dict:
        now = time.monotonic()
        elapsed = now - self._last_time
        disk = psutil.disk_io_counters()
        net = psutil.net_io_counters()

        if elapsed <= 0:
            return {}

        data: dict[str, float] = {}
        if disk is not None and self._last_disk is not None:
            data["disk_read_mb_s"] = max(0.0, (disk.read_bytes - self._last_disk.read_bytes) / _MB / elapsed)
            data["disk_write_mb_s"] = max(0.0, (disk.write_bytes - self._last_disk.write_bytes) / _MB / elapsed)
        if net is not None and self._last_net is not None:
            data["net_down_mbps"] = max(0.0, (net.bytes_recv - self._last_net.bytes_recv) * 8 / 1e6 / elapsed)
            data["net_up_mbps"] = max(0.0, (net.bytes_sent - self._last_net.bytes_sent) * 8 / 1e6 / elapsed)

        self._last_time = now
        self._last_disk = disk
        self._last_net = net
        return data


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
