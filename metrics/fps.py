"""Frame rate measurement.

Real per-game frame rates come from Intel's PresentMon (ETW based, needs admin and
the executable dropped into `tools/`). Without it we fall back to the DWM
composition counters, which track windowed/desktop presents.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

from winapi import composition_timing, performance_counter_ticks

_CREATE_NO_WINDOW = 0x08000000
_FRAME_TIME_COLUMNS = ("msbetweenpresents", "frametime", "msbetweendisplaychange")
_APP_COLUMNS = ("application", "processname")


def _tools_dirs() -> list[Path]:
    """Where PresentMon.exe may live, running from source or frozen by PyInstaller."""
    candidates = [Path(__file__).resolve().parents[1] / "tools"]
    if getattr(sys, "frozen", False):
        candidates.insert(0, Path(sys.executable).resolve().parent / "tools")
        bundle = getattr(sys, "_MEIPASS", "")
        if bundle:
            candidates.append(Path(bundle) / "tools")
    return candidates


def find_presentmon(configured: str = "") -> str | None:
    if configured and os.path.isfile(configured):
        return configured
    for tools in _tools_dirs():
        if tools.is_dir():
            for candidate in sorted(tools.glob("*.exe")):
                if "presentmon" in candidate.name.lower():
                    return str(candidate)
    for name in ("PresentMon.exe", "presentmon.exe", "PresentMon"):
        found = shutil.which(name)
        if found:
            return found
    for fixed in (
        r"C:\Program Files\Intel\PresentMon\PresentMon.exe",
        r"C:\Program Files (x86)\Intel\PresentMon\PresentMon.exe",
    ):
        if os.path.isfile(fixed):
            return fixed
    return None


def parse_header(line: str) -> tuple[int, int | None] | None:
    """Locate the frame time and application columns in a PresentMon CSV header.

    Returns None for anything that is not a usable header, which also filters out
    the warning and error text PresentMon prints before the CSV starts.
    """
    if "," not in line:
        return None
    columns = [column.strip().lower() for column in line.strip().split(",")]
    frame_column = next((columns.index(c) for c in _FRAME_TIME_COLUMNS if c in columns), None)
    if frame_column is None:
        return None
    app_column = next((columns.index(c) for c in _APP_COLUMNS if c in columns), None)
    return frame_column, app_column


def _field(line: str, index: int) -> str | None:
    """One CSV column, without splitting the rest of the row."""
    start = 0
    for _ in range(index):
        comma = line.find(",", start)
        if comma < 0:
            return None
        start = comma + 1
    end = line.find(",", start)
    if end < 0:
        end = len(line)
    while start < end and line[start] in " \t":
        start += 1
    while end > start and line[end - 1] in " \t\r\n":
        end -= 1
    return line[start:end]


def aggregate(samples, now: float, window: float = 1.0) -> float | None:
    """Mean frame rate of the busiest application in the last `window` seconds."""
    cutoff = now - window
    totals: dict[str, float] = {}
    counts: dict[str, int] = {}
    best_app = ""
    best_count = 0
    for timestamp, app, frame_ms in samples:
        if timestamp < cutoff:
            continue
        count = counts.get(app, 0) + 1
        counts[app] = count
        totals[app] = totals.get(app, 0.0) + frame_ms
        if count > best_count:
            best_count = count
            best_app = app
    if best_count == 0:
        return None
    mean_ms = totals[best_app] / best_count
    return 1000.0 / mean_ms if mean_ms > 0 else None


class PresentMonBackend:
    name = "PresentMon"

    def __init__(self, configured_path: str = "") -> None:
        exe = find_presentmon(configured_path)
        if exe is None:
            raise RuntimeError("PresentMon.exe not found - see README")
        self._exe = exe
        self._samples: deque[tuple[float, str, float]] = deque(maxlen=4000)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._proc: subprocess.Popen | None = None
        self._own_exe = os.path.basename(sys.executable).lower()
        self._names: dict[str, str] = {}
        self._started = False
        # Our own window presents frames too. Leaving that exe out of the trace
        # does not change the reported rate: those frames were already ignored.
        own = os.path.basename(sys.executable)
        arg_sets = (
            ["--output_stdout", "--no_console_stats", "--stop_existing_session", "--exclude", own],
            ["--output_stdout", "--no_console_stats", "--stop_existing_session"],
            ["-output_stdout", "-stop_existing_session", "-no_top"],
        )
        for args in arg_sets:
            if self._try_start(args):
                self._started = True
                break
        if not self._started:
            raise RuntimeError("PresentMon could not start (needs Administrator)")

    def _try_start(self, args: list[str]) -> bool:
        try:
            proc = subprocess.Popen(
                [self._exe, *args],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
                creationflags=_CREATE_NO_WINDOW,
            )
        except OSError:
            return False

        assert proc.stdout is not None
        columns = None
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            line = proc.stdout.readline()
            if not line:  # PresentMon exited, usually "access denied" without elevation
                break
            columns = parse_header(line)
            if columns is not None:
                break

        if columns is None:
            proc.terminate()
            return False

        frame_col, app_col = columns
        self._proc = proc
        threading.Thread(target=self._pump, args=(proc, frame_col, app_col), daemon=True).start()
        return True

    def _shared_name(self, app: str) -> str:
        cached = self._names.get(app)
        if cached is not None:
            return cached
        if len(self._names) > 64:
            self._names.clear()
        self._names[app] = app
        return app

    def _pump(self, proc: subprocess.Popen, frame_col: int, app_col: int | None) -> None:
        assert proc.stdout is not None
        own = self._own_exe
        own_len = len(own)
        for line in proc.stdout:
            if self._stop.is_set():
                break
            frame_text = _field(line, frame_col)
            if not frame_text:
                continue
            try:
                frame_ms = float(frame_text)
            except ValueError:
                continue
            if frame_ms <= 0:
                continue
            if app_col is None:
                app = "app"
            else:
                found = _field(line, app_col)
                app = "app" if found is None else found
            if len(app) == own_len and app.lower() == own:
                continue
            app = self._shared_name(app)
            with self._lock:
                self._samples.append((time.monotonic(), app, frame_ms))

    def read(self) -> float | None:
        now = time.monotonic()
        cutoff = now - 1.0
        with self._lock:
            samples = self._samples
            while samples and samples[0][0] < cutoff:
                samples.popleft()
            return aggregate(samples, now)

    def close(self) -> None:
        self._stop.set()
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()


class DwmBackend:
    """Counts frames the desktop compositor has displayed."""

    name = "DWM estimate"

    def __init__(self) -> None:
        if composition_timing() is None:
            raise RuntimeError("DWM composition timing unavailable")
        self._last: tuple[int, int] | None = None
        self._value: float | None = None

    def read(self) -> float | None:
        info = composition_timing()
        if info is None:
            return None
        counter, freq = performance_counter_ticks()
        frames = int(info.cFramesDisplayed)
        if self._last is None:
            self._last = (frames, counter)
            return None
        last_frames, last_counter = self._last
        elapsed = (counter - last_counter) / freq
        if elapsed < 0.25:
            return self._value
        self._last = (frames, counter)
        if frames < last_frames:
            return self._value
        self._value = (frames - last_frames) / elapsed
        return self._value

    def close(self) -> None:
        pass


class FpsProvider:
    """Picks the best available backend and keeps the rolling history."""

    WINDOW_SECONDS = 60.0
    GRAPH_POINTS = 120

    def __init__(self, presentmon_path: str = "") -> None:
        self._presentmon_path = presentmon_path
        self.primary: PresentMonBackend | None = None
        self.fallback: DwmBackend | None = None
        self.source = "unavailable"
        self.detail = ""
        self._active = False
        self._primary_failed = False
        self._fallback_failed = False
        self._history: deque[tuple[float, float]] = deque(maxlen=2000)

    def set_active(self, active: bool) -> None:
        """Start or stop frame capture. PresentMon is an ETW session, so leave it off when FPS is hidden."""
        if active == self._active:
            return
        self._active = active
        if active:
            self._ensure()
            return
        if self.primary is not None:
            self.primary.close()
            self.primary = None
        self._primary_failed = False
        self.source = "unavailable"

    def _ensure(self) -> None:
        if self.primary is None and not self._primary_failed:
            try:
                self.primary = PresentMonBackend(self._presentmon_path)
                self.detail = ""
            except Exception as exc:
                self.detail = str(exc)
                self._primary_failed = True
        if self.fallback is None and not self._fallback_failed:
            try:
                self.fallback = DwmBackend()
            except Exception:
                self._fallback_failed = True

    def reset_peaks(self) -> None:
        self._history.clear()

    def read(self) -> dict:
        if not self._active:
            return {
                "fps": None,
                "fps_min": None,
                "fps_max": None,
                "fps_avg": None,
                "fps_history": [],
                "fps_source": "unavailable",
            }
        value = None
        source = "unavailable"
        if self.primary is not None:
            value = self.primary.read()
            if value is not None:
                source = self.primary.name
        if value is None and self.fallback is not None:
            value = self.fallback.read()
            if value is not None:
                source = self.fallback.name
        self.source = source

        now = time.monotonic()
        if value is not None:
            self._history.append((now, value))
        cutoff = now - self.WINDOW_SECONDS
        while self._history and self._history[0][0] < cutoff:
            self._history.popleft()

        values = [v for _, v in self._history]
        return {
            "fps": value,
            "fps_min": min(values) if values else None,
            "fps_max": max(values) if values else None,
            "fps_avg": sum(values) / len(values) if values else None,
            "fps_history": values[-self.GRAPH_POINTS :],
            "fps_source": source,
        }

    def close(self) -> None:
        self._active = False
        for backend in (self.primary, self.fallback):
            if backend is not None:
                backend.close()
        self.primary = None
        self.fallback = None
