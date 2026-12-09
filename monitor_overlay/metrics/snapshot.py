"""The single data structure the overlay renders from."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Snapshot:
    fps: float | None = None
    fps_min: float | None = None
    fps_max: float | None = None
    fps_avg: float | None = None
    fps_history: list[float] = field(default_factory=list)
    fps_source: str = "unavailable"

    cpu_total: float = 0.0
    cpu_effective_peak: float = 0.0
    cpu_cores: list[float] = field(default_factory=list)
    cpu_ghz: float | None = None
    cpu_ghz_peak: float | None = None
    cpu_temp: float | None = None
    cpu_temp_source: str = "unavailable"

    gpu_name: str = ""
    gpu_util: float | None = None
    gpu_vram_used_mb: float | None = None
    gpu_vram_total_mb: float | None = None
    gpu_temp: float | None = None
    gpu_ghz: float | None = None

    ram_used_gb: float = 0.0
    ram_total_gb: float = 0.0
    ram_percent: float = 0.0

    disk_read_mb_s: float | None = None
    disk_write_mb_s: float | None = None
    net_down_mbps: float | None = None
    net_up_mbps: float | None = None

    app_name: str = ""
    app_cpu: float | None = None
    app_ram_mb: float | None = None

    foreground_exe: str = ""
    foreground_pid: int = 0
    foreground_fullscreen: bool = False
