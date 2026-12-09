# How the numbers are collected

Windows does not have one API that returns "FPS, CPU, GPU, and RAM". Each figure on the bar is a different kind of measurement, read from a different part of the system. This note is the map of those sources: which facility produces the number, what the number actually means, and which cases need extra privileges.

The overlay is a tray application. A background thread samples every source on a timer (500 ms by default, adjustable from 100 ms to 2 s) and publishes one `Snapshot`. The window on screen only paints that snapshot. It never queries Windows itself.

Two ideas cover almost every reading.

**A utilisation is a ratio of time.** The processor and the GPU do not publish "I am 40% busy" as a live gauge. The operating system counts how long a unit was idle or busy, and the percentage is the busy time divided by the elapsed time since the previous sample. The first sample after startup is thrown away, because there is no earlier count to subtract.

**A throughput is a difference of counters.** Disk bytes and network bytes are running totals that only ever increase. The rate on the bar is `(new total − previous total) / seconds since the last sample`.

## CPU load

Per-core load comes from `psutil.cpu_percent(percpu=True)`. On Windows that wraps the processor-performance counters the kernel already keeps: for each logical processor, a count of idle time and a count of total time. The provider calls it once at startup and discards the result, so the first real sample has a baseline.

The headline CPU percentage is the arithmetic mean of those logical processors. A machine with 16 logical processors at 50% each reports 50%, which is the same convention Task Manager uses for the overall figure. It cannot exceed 100%, because a core cannot be busy for more time than has elapsed.

The small bars are those same per-core samples, one bar per logical processor, coloured from green through yellow to red as the load rises.

## The CPU figure that can exceed 100%

The second CPU number is a different counter, read through the Performance Data Helper (PDH), the same library Performance Monitor uses:

```
\Processor Information(_Total)\% Processor Utility
```

`% Processor Time` asks "what fraction of the last interval was the core executing?". `% Processor Utility` asks "how much work was completed, compared with the work this CPU would complete if it ran at its nameplate clock the whole time?". When cores boost above that nameplate, the same interval of fully busy time counts as more than 100% of the nameplate. That is why the figure can read 112% on a CPU whose utilisation is only 80%.

PDH formats that counter with `PDH_FMT_NOCAP100`. Without that flag the API clamps the result at 100 and the boost information disappears. The overlay keeps the highest value seen since launch and shows it as the session peak. Resetting min/max clears that memory; it does not change what Windows is counting.

If the PDH query cannot be opened, the fallback is `utilisation × (current GHz / nameplate GHz)`, which is the same idea computed from the two numbers the bar already has.

## CPU clock

The GHz reading is not a direct frequency query on the happy path. PDH exposes:

```
\Processor Information(_Total)\% Processor Performance
```

That counter is the average frequency over the interval, expressed as a percentage of the processor's base frequency. The base frequency comes from `psutil.cpu_freq().max`. On Windows that value is the nameplate clock (the one on the box), not the turbo clock. Current GHz is therefore:

```
nameplate GHz × % Processor Performance / 100
```

A 3.20 GHz part reporting 140% performance is running at 4.48 GHz. The session peak next to it is the highest of those derived values since launch.

If the performance counter is missing, the provider falls back to `psutil.cpu_freq().current`, which is Windows' own current-frequency estimate.

## CPU temperature

Package temperature is the one CPU number Windows does not give to an ordinary program. The sensor lives in the CPU (a model-specific register or an ACPI thermal zone) and reading it takes a kernel driver. That is the same reason Steam's overlay has a "kernel driver based metrics" switch. GPU temperature does not have this problem: the NVIDIA driver already exposes it.

With that switch on, a separate thread checks sources in this order, every 4 seconds. Temperature moves slowly, and two of the fallbacks launch PowerShell, so this thread is deliberately slower than the main sampler. If nothing answers, the wait backs off toward 30 seconds instead of spawning shells on every tick.

1. **LibreHardwareMonitor web server.** A GET to `http://127.0.0.1:8085/data.json`. The JSON is a tree of sensors. The walk prefers a package reading (`CPU Package`, `Tctl/Tdie`, and the same family of labels) and otherwise takes the hottest temperature in the tree. This is the reliable path. LibreHardwareMonitor has to be installed, its remote web server enabled, and left running. Its driver is what actually reads the sensor.
2. **Windows thermal-zone performance counters,** `\Thermal Zone Information(*)\Temperature`. These are readable by a standard user and need no extra driver. The raw value may be Celsius, Kelvin, or tenths of a Kelvin; values outside a plausible CPU range (about 5 °C to 125 °C) are discarded. Many laptops publish a zone that is not the CPU package, or a constant placeholder.
3. **LibreHardwareMonitor's WMI provider,** `root/LibreHardwareMonitor`, class `Sensor`, filtered to temperature sensors whose name looks like a package or core.
4. **ACPI thermal zones** through WMI, `root/wmi`, class `MSAcpi_ThermalZoneTemperature`. `CurrentTemperature` is tenths of a Kelvin, so Celsius is `value / 10 − 273.15`.

The status line in Settings names whichever source actually returned a number.

## GPU

GPU figures come from the NVIDIA Management Library (NVML), the same library `nvidia-smi` is built on. The Python package `nvidia-ml-py` loads `nvml.dll`, which ships with the NVIDIA driver. The provider initialises NVML, takes device 0, and reads:

| Reading | NVML call | Meaning |
| --- | --- | --- |
| Utilisation | `nvmlDeviceGetUtilizationRates` | Percent of time the graphics engine was busy in the driver's last sample period |
| VRAM | `nvmlDeviceGetMemoryInfo` | Bytes allocated on the card, shown as used / total in MB |
| Temperature | `nvmlDeviceGetTemperature` (`NVML_TEMPERATURE_GPU`) | The GPU die sensor, in Celsius |
| Clock | `nvmlDeviceGetClockInfo` (`NVML_CLOCK_GRAPHICS`) | Current graphics clock, converted from MHz to GHz |
| Name | `nvmlDeviceGetName` | The adapter name, kept for the status page |

If NVML cannot open (driver missing, or no NVIDIA device), the provider starts one long-lived `nvidia-smi` process with `--query-gpu` and `-l 1`, and a thread keeps the latest CSV line. That avoids launching a new process on every sample. The query asks for the same six fields.

There is no AMD or Intel path. On a machine without an NVIDIA driver the GPU fields stay blank. On a laptop with two GPUs, device 0 is whichever adapter the NVIDIA driver enumerates first, which is usually the discrete GPU.

## Memory

System RAM comes from `psutil.virtual_memory()`, which on Windows is `GlobalMemoryStatusEx`.

The bar shows `(total − available) / total`, in gigabytes. `available` includes standby cache: memory Windows is using as cache but can hand to a program immediately. That is Task Manager's "In use" column. Using `total − free` would count the cache as used and the number would sit much higher than Task Manager on an idle machine.

## Disk and network

Both are rates computed from cumulative counters, as described at the top.

Disk uses `psutil.disk_io_counters()`, the sum of bytes read and bytes written across physical disks. The bar shows each delta in megabytes per second (`bytes / 1024² / seconds`). It is machine-wide I/O. A game, a browser download writing to disk, and Windows Update all add together.

Network uses `psutil.net_io_counters()`, the sum of bytes received and bytes sent across interfaces. The conversion is:

```
megabits per second = (delta bytes × 8) / 1,000,000 / seconds
```

The `× 8` turns bytes into bits, and the divisor is the decimal mega that internet plans use. One megabyte transferred in one second is about 8 Mbps. The unit is written as Mbps on purpose so it is not read as megabytes. The total includes every interface Windows is counting: Ethernet, Wi-Fi, VPN, and virtual adapters. It is a throughput, measured from byte counters. It is not latency, and it is not signal strength.

A negative delta (a counter reset after sleep or a driver reload) is clamped to zero.

## The focused application

The focused window is identified with Win32, not with a process list scan:

1. `GetForegroundWindow` returns the window that has focus.
2. `GetWindowThreadProcessId` returns the process id that owns it.
3. `OpenProcess` with `PROCESS_QUERY_LIMITED_INFORMATION`, then `QueryFullProcessImageNameW`, returns the executable name. That access right is enough to read the image name without being able to touch the process.

"Fullscreen" here is a size test: the window rectangle covers the primary display (`GetSystemMetrics` for screen width and height). It is used to hide the bar unless a fullscreen window is focused. It does not ask the graphics runtime whether the swap chain is exclusive fullscreen.

CPU and memory for that process come from `psutil.Process`. Process CPU time is reported against a single logical processor, so a process using four cores reports about 400%. Dividing by the logical processor count puts it on the same 0–100% scale as the system CPU figure, where 100% means the whole package. The first observation of a process only records the name, because `cpu_percent` needs a previous sample to subtract. Memory is the process working set (`rss` on Windows), in megabytes: the physical RAM currently charged to that process.

## Frame rate

Frame rate is the measurement that needs the most machinery, because a frame time belongs to another process.

### PresentMon, the accurate path

Intel PresentMon watches present events through Event Tracing for Windows (ETW). A present is the call a game or the desktop makes when a finished frame is ready to be shown. PresentMon writes one CSV row per present. The column that matters is the time since the previous present: `msBetweenPresents` in PresentMon 1.x, `FrameTime` in 2.x. Frames per second is the inverse:

```
FPS = 1000 / mean frame time in milliseconds
```

The provider keeps a short queue of `(time, application, frame time)` and, once a second of samples is in hand, does three things:

- Drops anything older than one second.
- Groups the rest by application.
- Averages the group with the most presents.

The busiest application is the one on screen. A game producing 60 presents a second outranks a browser producing 15, so the bar follows the game without a setting for "which process". Rows whose application name is the overlay's own executable are ignored, so the tool does not measure itself.

The 60-second minimum, maximum, and average are taken from that one-second series, not from every raw present. The sparkline is the last 120 of those points. A red mark is a point below 60% of the average in the window.

Starting an ETW trace session is a privileged operation. Windows allows it for administrators, and for members of the local **Performance Log Users** group. The overlay offers both: join that group once and sign back in, or run elevated (including a scheduled task that starts the elevated process at logon without a prompt). PresentMon 2.x is launched with `--output_stdout` so the rows can be parsed as they arrive; if that process exits before a CSV header appears, the 1.x argument spelling is tried. The executable is looked up in `tools\`, then on `PATH`, then under `C:\Program Files\Intel\PresentMon\`. It is not stored in this repository.

### Desktop Window Manager, the fallback

If PresentMon is missing or the trace is refused, frame rate falls back to `DwmGetCompositionTimingInfo`. The field `cFramesDisplayed` is a running count of frames the Desktop Window Manager has composed. The provider subtracts the previous count and divides by the elapsed time from `QueryPerformanceCounter`. Samples closer together than 250 ms are ignored so a short interval cannot explode into a nonsense rate.

That number is the compositor's own frame rate for the desktop. It tracks a windowed application reasonably well, because DWM is the component flipping those frames. It is the wrong number for a game in exclusive fullscreen, where the game presents straight to the display and DWM is no longer in the path. The status page names the source `PresentMon` or `DWM estimate`, so the two are not confused.

If neither source can start, the FPS fields render as `--`. Every other metric still updates.

## What the window is doing while this runs

The bar is a frameless Qt window. After it is shown, Win32 extended styles are added: `WS_EX_LAYERED` (per-pixel alpha, so the text can stay opaque while the background follows the opacity slider), `WS_EX_TRANSPARENT` (clicks fall through to the game), `WS_EX_NOACTIVATE` (showing the bar does not steal focus), and `WS_EX_TOOLWINDOW` (it stays off the taskbar and Alt-Tab). `SetWindowPos` with `HWND_TOPMOST` puts it above the game, and a timer repeats that call because fullscreen applications replace the top of the z-order.

The sampler thread and the window thread never share the counters directly. The sampler emits the snapshot on a Qt signal, and Qt delivers it on the UI thread before the next paint.
