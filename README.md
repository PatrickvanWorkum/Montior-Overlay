# Monitor Overlay

A Windows performance overlay that draws a live resource bar over the desktop or a game, without opening Task Manager. It runs from the system tray. A background thread samples CPU, GPU, memory, disk, network, and frame rate, and a click-through window paints the result. The bar follows the layout of Steam's in-game performance monitor, and adds disk, network, GPU temperature, and the focused application's own usage.

![Overlay bar at each detail level](preview.png)

The full account of where each number comes from, which Windows API produces it, and why frame rate and CPU temperature need extra privileges, is in [How the numbers are collected](docs/metrics.md).

## The bar

```
FPS 60 ↓59 ↑60 | ▁▂▃ 60/27 | CPU 82%/↑112% ▊▍▇ 80°C 3.21/↑3.22 GHz | GPU 15% 927.0/6144.0 MB | RAM 27.1/31.8 GB
```

| Field | Meaning |
| --- | --- |
| `FPS` | Frames per second, then the lowest and highest over the last 60 seconds |
| Graph | That same 60-second window. The labels are the plot's high and low. Red marks are stutters |
| `CPU` | Average utilisation across logical processors, then the session peak |
| Bars | One bar per logical processor, green through yellow to red |
| `°C` | Hottest CPU package sensor. Requires a kernel driver; see below |
| `GHz` | Average core clock, then the highest clock seen this session |
| `GPU` | Graphics-engine utilisation, then video memory in use against total |
| `RAM` | Physical memory in use against memory installed |
| `DISK` | Read and write throughput across physical disks |
| `NET` | Download and upload across all interfaces, in megabits per second |
| `APP` | CPU and memory of the process that owns the focused window |

The second CPU figure is allowed to pass 100%. It is work completed relative to the processor's nameplate clock, so a core that is boosting reports more than 100%. That is the `% Processor Utility` counter, read without the 100% cap. The first figure is ordinary utilisation and stays within 0–100%.

If the bar would be wider than the screen, the text shrinks to fit.

## Requirements

- Windows 10 or later
- Python 3.11+ to build from source
- An NVIDIA driver for the GPU readings. CPU, RAM, disk, and network do not need one
- [PresentMon](https://github.com/GameTechDev/PresentMon/releases) placed at `tools\PresentMon.exe`, for per-application frame time. The binary is not part of this repository
- [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) left running with its remote web server on, for CPU temperature

## Run

```powershell
.\setup.ps1      # once: creates .venv and installs dependencies
.\build_exe.ps1  # builds the runnable copy
.\run.bat        # starts it
```

Launch `Monitor Overlay\Monitor Overlay.exe`. After a code change, rebuild, then run. Settings are stored in `%APPDATA%\MonitorOverlay\settings.json`. Left-click the tray icon to open them.

![Control window](preview_control.png)

The control window covers overlay corner, four detail levels, the FPS and per-core graphs, text size, contrast, and background opacity. Additional metrics (disk, network, GPU temperature, focused-app usage) appear from the CPU and GPU detail level upward. Advanced settings choose the display, the sampling interval, the distance from the screen edge, a clock, and whether the bar shows only while a fullscreen window is focused. The status page names the live source behind frame rate, GPU, and CPU temperature.

## Privileges

**Frame rate.** Measuring another process's presents means starting an Event Tracing for Windows session, which Windows restricts to administrators and to members of Performance Log Users. From Settings, either join that group once and sign back in, or start elevated. A scheduled task is available so an elevated start at logon does not prompt. Without a trace session the bar falls back to the Desktop Window Manager's composition rate, which follows windowed applications and does not follow an exclusive-fullscreen game. If that fallback is unavailable too, FPS reads `--` and every other metric still works.

**CPU temperature.** Windows does not expose package temperature to a normal program. Install LibreHardwareMonitor, enable *Options → Remote Web Server → Run*, and leave it running. The overlay reads `http://127.0.0.1:8085/data.json`. Its WMI provider and the ACPI thermal zones are tried afterwards; a lot of laptops expose neither. GPU temperature comes from the NVIDIA driver and needs none of this.

## Layout

```
__main__.py       entry point
app.py            tray icon and wiring
autostart.py      Run key, scheduled task, elevation
config.py         settings, JSON persistence
pdh.py            performance-counter queries
winapi.py         click-through, topmost, foreground window
metrics/          one provider per reading, sampled off the UI thread
ui/overlay.py     the bar, drawn with QPainter
ui/control.py     the settings window
assets/           application icon
docs/metrics.md   where each number comes from
tests/            run each file with the venv interpreter
tools/            PresentMon.exe (not committed), icon generator, preview renderer
```

The overlay window is frameless, per-pixel alpha, click-through, and always on top, so the bar never takes mouse input. Topmost is reasserted every 1.5 seconds because games replace the top of the z-order.

## Tests

```powershell
.venv\Scripts\python.exe tests\test_fps.py
.venv\Scripts\python.exe tests\test_overlay_layout.py
.venv\Scripts\python.exe tests\test_layout_and_hotkey.py
.venv\Scripts\python.exe tools\render_preview.py preview.png
```

`test_fps.py` feeds PresentMon's CSV format through the parser and the one-second aggregation. A real trace session needs elevation, so the test uses a canned stream rather than the installed executable.
