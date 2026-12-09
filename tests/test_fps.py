"""Tests for PresentMon output handling. Run with: .venv\\Scripts\\python.exe tests\\test_fps.py

The end-to-end case uses a batch file that emits a canned CSV stream, because real
PresentMon needs Administrator and so cannot run unattended.
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from monitor_overlay.metrics.fps import PresentMonBackend, aggregate, parse_header  # noqa: E402

V1_HEADER = (
    "Application,ProcessID,SwapChainAddress,Runtime,SyncInterval,PresentFlags,Dropped,"
    "TimeInSeconds,msInPresentAPI,msBetweenPresents,msUntilRenderComplete,msUntilDisplayed,"
    "msBetweenDisplayChange"
)
V2_HEADER = (
    "Application,ProcessID,SwapChainAddress,PresentRuntime,SyncInterval,PresentFlags,"
    "AllowsTearing,PresentMode,FrameType,CPUStartTime,FrameTime,CPUBusy,CPUWait,GPULatency,"
    "GPUTime,GPUBusy,GPUWait,DisplayLatency,DisplayedTime,AnimationError,AnimationTime,"
    "AllInputToPhotonLatency,ClickToPhotonLatency,InstrumentedLatency"
)
NOT_HEADERS = [
    "warning: PresentMon requires elevated privilege in order to query processes that are",
    "error: failed to start trace session: access denied.",
    "PresentMon 2.6.1",
    "",
]


def test_parse_header() -> None:
    v1 = parse_header(V1_HEADER)
    assert v1 is not None, "v1 header should be recognised"
    frame_column, app_column = v1
    assert V1_HEADER.split(",")[frame_column] == "msBetweenPresents"
    assert V1_HEADER.split(",")[app_column] == "Application"

    v2 = parse_header(V2_HEADER)
    assert v2 is not None, "v2 header should be recognised"
    frame_column, app_column = v2
    assert V2_HEADER.split(",")[frame_column] == "FrameTime"
    assert V2_HEADER.split(",")[app_column] == "Application"

    for line in NOT_HEADERS:
        assert parse_header(line) is None, f"should not parse as a header: {line!r}"
    print("parse_header ok")


def test_aggregate() -> None:
    now = 1000.0
    assert aggregate([], now) is None

    # 16.667 ms frames is 60 fps.
    samples = [(now - 0.5 + index * 0.01, "game.exe", 16.667) for index in range(40)]
    fps = aggregate(samples, now)
    assert fps is not None and abs(fps - 60.0) < 0.1, fps

    # A busier application wins over a background one with few frames.
    samples += [(now - 0.5, "idle.exe", 200.0), (now - 0.4, "idle.exe", 200.0)]
    fps = aggregate(samples, now)
    assert fps is not None and abs(fps - 60.0) < 0.1, fps

    # Samples older than the window are ignored.
    assert aggregate([(now - 30.0, "game.exe", 16.667)], now) is None
    print("aggregate ok")


def test_backend_reads_a_csv_stream() -> None:
    row = ["game.exe", "4242", "0x0", "DXGI", "1", "0", "0", "Hardware", "Application", "1.0"]
    row += ["16.667"] + ["0.0"] * (len(V2_HEADER.split(",")) - len(row) - 1)
    script = Path(tempfile.gettempdir()) / "fake_presentmon.bat"
    lines = ["@echo off", f"echo {V2_HEADER}"]
    lines += [f"echo {','.join(row)}" for _ in range(90)]
    lines.append("ping -n 6 127.0.0.1 >nul")  # stay alive like the real tool
    script.write_text("\r\n".join(lines) + "\r\n", encoding="ascii")

    backend = PresentMonBackend(str(script))
    try:
        deadline = time.monotonic() + 5.0
        fps = None
        while time.monotonic() < deadline:
            fps = backend.read()
            if fps is not None:
                break
            time.sleep(0.1)
        assert fps is not None, "backend produced no frame rate"
        assert abs(fps - 60.0) < 0.5, fps
    finally:
        backend.close()
        # cmd.exe keeps the script open for a moment after being terminated.
        for _ in range(20):
            try:
                script.unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.25)
    print("backend stream ok")


if __name__ == "__main__":
    test_parse_header()
    test_aggregate()
    test_backend_reads_a_csv_stream()
    print("\nall fps tests passed")
