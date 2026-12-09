"""CPU temperature, which on Windows always needs help from a kernel driver.

Checked in order of preference:
  1. LibreHardwareMonitor / OpenHardwareMonitor remote web server (JSON, cheap).
  2. The LibreHardwareMonitor WMI provider.
  3. ACPI thermal zones, which are coarse but need nothing installed.
"""

from __future__ import annotations

import ctypes
import http.client
import json
import re
import subprocess
import threading
import time
from ctypes import wintypes

_CREATE_NO_WINDOW = 0x08000000
_PREFERRED_LABELS = ("cpu package", "core (tctl/tdie)", "cpu total", "package", "tctl")
_TEMP_VALUE = re.compile(r"\s*([\d.]+)\s*°?\s*C")
_PDH_MORE_DATA = 0x800007D2
_PDH_FMT_DOUBLE = 0x00000200
_pdh = ctypes.WinDLL("pdh")


class _CounterValue(ctypes.Structure):
    _fields_ = [
        ("CStatus", wintypes.DWORD),
        ("_padding", ctypes.c_uint32),
        ("doubleValue", ctypes.c_double),
    ]


def _as_celsius(raw: float) -> float | None:
    """Thermal-zone counters arrive as Celsius, Kelvin, or tenths of a Kelvin."""
    if 5.0 <= raw <= 125.0:
        celsius = raw
    elif 250.0 <= raw <= 400.0:
        celsius = raw - 273.15
    elif 2500.0 <= raw <= 4000.0:
        celsius = raw / 10.0 - 273.15
    else:
        return None
    if 5.0 <= celsius <= 125.0:
        return celsius
    return None


def _zone_paths() -> list[str]:
    wildcard = r"\Thermal Zone Information(*)\Temperature"
    needed = wintypes.DWORD(0)
    status = _pdh.PdhExpandWildCardPathW(None, wildcard, None, ctypes.byref(needed), 0)
    if (status & 0xFFFFFFFF) != _PDH_MORE_DATA or needed.value <= 1:
        return []
    buffer = ctypes.create_unicode_buffer(needed.value)
    written = wintypes.DWORD(len(buffer))
    if _pdh.PdhExpandWildCardPathW(None, wildcard, buffer, ctypes.byref(written), 0) != 0:
        return []
    return [part for part in ctypes.wstring_at(buffer, written.value).split("\x00") if part]


class _ThermalZones:
    """Windows' own thermal-zone counters. No extra driver, and readable by a standard user."""

    def __init__(self) -> None:
        self._query = ctypes.c_void_p()
        self._handles: list[ctypes.c_void_p] = []
        self.available = False
        self._open()

    def _open(self) -> None:
        paths = _zone_paths()
        if not paths or _pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._query)) != 0:
            return
        for path in paths:
            handle = ctypes.c_void_p()
            if _pdh.PdhAddEnglishCounterW(self._query, path, 0, ctypes.byref(handle)) == 0:
                self._handles.append(handle)
        if not self._handles:
            self.close()
            return
        _pdh.PdhCollectQueryData(self._query)
        self.available = True

    def read(self) -> float | None:
        if not self.available or _pdh.PdhCollectQueryData(self._query) != 0:
            return None
        hottest: float | None = None
        for handle in self._handles:
            value = _CounterValue()
            if _pdh.PdhGetFormattedCounterValue(handle, _PDH_FMT_DOUBLE, None, ctypes.byref(value)) != 0:
                continue
            celsius = _as_celsius(value.doubleValue)
            if celsius is not None and (hottest is None or celsius > hottest):
                hottest = celsius
        return hottest

    def close(self) -> None:
        self.available = False
        self._handles.clear()
        if self._query:
            _pdh.PdhCloseQuery(self._query)
            self._query = ctypes.c_void_p()


def _powershell(script: str, timeout: float = 6.0) -> str | None:
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=_CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None


def _hottest_cpu(tree: dict) -> float | None:
    found: list[tuple[str, float]] = []

    def walk(node: dict) -> None:
        text = node.get("Text", "")
        value = node.get("Value", "")
        match = _TEMP_VALUE.match(str(value))
        if match:
            found.append((text.lower(), float(match.group(1))))
        for child in node.get("Children", []) or []:
            walk(child)

    walk(tree)
    if not found:
        return None
    for keyword in _PREFERRED_LABELS:
        for label, value in found:
            if keyword in label:
                return value
    return max(value for _, value in found)


def _from_lhm_wmi() -> float | None:
    out = _powershell(
        "Get-CimInstance -Namespace root/LibreHardwareMonitor -ClassName Sensor "
        "-ErrorAction Stop | Where-Object SensorType -eq 'Temperature' | "
        "Where-Object Name -match 'Package|Tctl|Total|Core' | "
        "Sort-Object Value -Descending | Select-Object -First 1 -ExpandProperty Value"
    )
    try:
        return float(out) if out else None
    except ValueError:
        return None


def _from_thermal_zone() -> float | None:
    out = _powershell(
        "(Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature "
        "-ErrorAction Stop | Measure-Object CurrentTemperature -Maximum).Maximum"
    )
    try:
        kelvin_tenths = float(out) if out else 0.0
    except ValueError:
        return None
    celsius = kelvin_tenths / 10.0 - 273.15
    # Many laptops report a constant placeholder; treat obvious junk as missing.
    if celsius < 5 or celsius > 125:
        return None
    return celsius


class CpuTemperatureProvider:
    """Polls slowly on a background thread; temperature moves far slower than load."""

    def __init__(self, port: int = 8085, interval: float = 4.0) -> None:
        self.port = port
        self.interval = interval
        self.enabled = False
        self.source = "unavailable"
        self._value: float | None = None
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._zones: _ThermalZones | None = None
        self._http: http.client.HTTPConnection | None = None
        self._next_shell = 0.0
        self._shell_gap = 20.0

    def set_enabled(self, enabled: bool) -> None:
        if enabled == self.enabled:
            return
        self.enabled = enabled
        if enabled:
            self._next_shell = 0.0
            self._shell_gap = 20.0
            self._stop.clear()
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._loop, daemon=True)
                self._thread.start()
            self._wake.set()
        else:
            self._close_http()
            with self._lock:
                self._value = None
            self.source = "disabled"

    def _close_http(self) -> None:
        conn = self._http
        self._http = None
        if conn is not None:
            try:
                conn.close()
            except OSError:
                pass

    def _fetch_web(self) -> float | None:
        value, failed = self._fetch_web_once()
        if failed:
            value, _failed = self._fetch_web_once()
        return value

    def _fetch_web_once(self) -> tuple[float | None, bool]:
        conn = self._http
        try:
            if conn is None:
                conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=0.4)
                self._http = conn
            conn.request("GET", "/data.json")
            response = conn.getresponse()
            payload = response.read()
        except (OSError, http.client.HTTPException, TimeoutError):
            self._close_http()
            return None, True
        if response.status != 200:
            self._close_http()
            return None, True
        try:
            tree = json.loads(payload)
        except ValueError:
            return None, False
        return _hottest_cpu(tree), False

    def _read_fast(self) -> tuple[float | None, str]:
        web = self._fetch_web()
        if web is not None:
            return web, "LibreHardwareMonitor web server"
        if self._zones is None:
            self._zones = _ThermalZones()
        zone = self._zones.read() if self._zones is not None else None
        if zone is not None:
            return zone, "Windows thermal zone"
        return None, "unavailable"

    def _read_shell(self) -> tuple[float | None, str]:
        for reader, label in (
            (_from_lhm_wmi, "LibreHardwareMonitor WMI"),
            (_from_thermal_zone, "ACPI thermal zone"),
        ):
            value = reader()
            if value is not None:
                return value, label
        return None, "unavailable"

    def _loop(self) -> None:
        while not self._stop.is_set():
            if not self.enabled:
                self._close_http()
                self._wake.wait(1.0)
                self._wake.clear()
                continue

            value, source = self._read_fast()
            if value is None:
                now = time.monotonic()
                if now >= self._next_shell:
                    # PowerShell startup dwarfs the rest of the overlay, and temperature
                    # moves slowly, so the shell fallback is kept on a long interval.
                    value, source = self._read_shell()
                    if value is None:
                        self._shell_gap = min(120.0, self._shell_gap * 2.0)
                        source = "unavailable"
                    else:
                        self._shell_gap = 20.0
                    self._next_shell = now + self._shell_gap
                else:
                    with self._lock:
                        value, source = self._value, self.source

            with self._lock:
                self._value = value
            self.source = source or "unavailable"
            self._stop.wait(self.interval)

    def read(self) -> dict:
        with self._lock:
            return {"cpu_temp": self._value, "cpu_temp_source": self.source}

    def close(self) -> None:
        self._stop.set()
        self._wake.set()
        self._close_http()
        if self._zones is not None:
            self._zones.close()
