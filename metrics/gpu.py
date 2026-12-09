"""GPU metrics via NVML, falling back to a streaming nvidia-smi process."""

from __future__ import annotations

import shutil
import subprocess
import threading


class _NvmlBackend:
    name = "nvml"

    def __init__(self) -> None:
        import pynvml  # provided by the nvidia-ml-py package

        self._nvml = pynvml
        pynvml.nvmlInit()
        if pynvml.nvmlDeviceGetCount() < 1:
            pynvml.nvmlShutdown()
            raise RuntimeError("no NVML devices")
        self._handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        raw = pynvml.nvmlDeviceGetName(self._handle)
        self.gpu_name = raw.decode() if isinstance(raw, bytes) else raw

    def read(self, temperature: bool = True) -> dict:
        nvml = self._nvml
        data = {"gpu_name": self.gpu_name}
        try:
            data["gpu_util"] = float(nvml.nvmlDeviceGetUtilizationRates(self._handle).gpu)
        except nvml.NVMLError:
            pass
        try:
            mem = nvml.nvmlDeviceGetMemoryInfo(self._handle)
            data["gpu_vram_used_mb"] = mem.used / (1024 * 1024)
            data["gpu_vram_total_mb"] = mem.total / (1024 * 1024)
        except nvml.NVMLError:
            pass
        if temperature:
            try:
                data["gpu_temp"] = float(
                    nvml.nvmlDeviceGetTemperature(self._handle, nvml.NVML_TEMPERATURE_GPU)
                )
            except nvml.NVMLError:
                pass
        return data

    def close(self) -> None:
        try:
            self._nvml.nvmlShutdown()
        except Exception:
            pass


class _SmiBackend:
    """Keeps one long-lived `nvidia-smi -l 1` process instead of polling it."""

    name = "nvidia-smi"
    QUERY = "name,utilization.gpu,memory.used,memory.total,temperature.gpu,clocks.current.graphics"

    def __init__(self) -> None:
        exe = shutil.which("nvidia-smi")
        if not exe:
            raise RuntimeError("nvidia-smi not found")
        self._latest: dict = {}
        self._lock = threading.Lock()
        self._proc = subprocess.Popen(
            [exe, f"--query-gpu={self.QUERY}", "--format=csv,noheader,nounits", "-l", "1"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            creationflags=0x08000000,  # CREATE_NO_WINDOW
        )
        self._thread = threading.Thread(target=self._pump, daemon=True)
        self._thread.start()

    def _pump(self) -> None:
        assert self._proc.stdout is not None
        for line in self._proc.stdout:
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 6:
                continue

            def num(text: str) -> float | None:
                try:
                    return float(text)
                except ValueError:
                    return None

            clock = num(parts[5])
            with self._lock:
                self._latest = {
                    "gpu_name": parts[0],
                    "gpu_util": num(parts[1]),
                    "gpu_vram_used_mb": num(parts[2]),
                    "gpu_vram_total_mb": num(parts[3]),
                    "gpu_temp": num(parts[4]),
                    "gpu_ghz": clock / 1000.0 if clock else None,
                }

    def read(self, temperature: bool = True) -> dict:
        with self._lock:
            latest = self._latest
            if temperature or not latest:
                return dict(latest)
            return {key: value for key, value in latest.items() if key != "gpu_temp"}

    def close(self) -> None:
        if self._proc.poll() is None:
            self._proc.terminate()


class GpuProvider:
    def __init__(self) -> None:
        self.backend = None
        self.source = "unavailable"
        self._started = False

    def ensure(self) -> None:
        if self._started:
            return
        self._started = True
        for factory in (_NvmlBackend, _SmiBackend):
            try:
                self.backend = factory()
                self.source = self.backend.name
                break
            except Exception:
                continue

    def read(self, temperature: bool = True) -> dict:
        self.ensure()
        if self.backend is None:
            return {}
        try:
            return self.backend.read(temperature)
        except Exception:
            return {}

    def close(self) -> None:
        if self.backend is not None:
            self.backend.close()
