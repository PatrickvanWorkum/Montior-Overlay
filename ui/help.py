"""Scrollable explanation of every overlay number and how it is calculated."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from . import theme

HELP_HTML = """
<h2>How each number is calculated</h2>
<p>The overlay samples about twice a second (the Advanced sampling interval).
Dashes (<code>--</code>) mean that source is not available on this PC yet.</p>

<h3>FPS</h3>
<p><b>What you see.</b> Current frames per second, then the lowest (down arrow) and
highest (up arrow) over the last 60 seconds. The sparkline is that same window;
the two numbers on its right are the plot's high and low. Red marks are frames
that dropped below 60% of the average (stutters).</p>
<p><b>How it is measured.</b> Windows does not give a normal program another
app's frame rate. Intel PresentMon, in <code>tools\\</code>, starts an ETW trace
and records each presented frame. Frame time in milliseconds becomes FPS with
<code>1000 / frame_ms</code>, averaged over the busiest application in the last
second. Starting that trace needs Administrator or membership in Performance
Log Users. Without it, the bar uses the Desktop Window Manager's composition
counter, which follows windowed applications and does not follow an
exclusive-fullscreen game. If neither source is available, FPS stays
<code>--</code>.</p>

<h3>CPU</h3>
<p><b>What you see.</b> Average utilisation across every logical core, then the
session peak. The peak can go past 100%. The small bars are one per logical core,
coloured green / yellow / red by load.</p>
<p><b>How it is measured.</b> Per-core load comes from Windows via <code>psutil</code>
(the same idle-time accounting Task Manager uses). The figure that can exceed 100%
is the <code>% Processor Utility</code> performance counter: load measured against
the CPU's nameplate clock, so boost clocks push it past 100%. Clock speeds use
<code>% Processor Performance</code> times the nameplate GHz.</p>

<h3>CPU temperature (&deg;C)</h3>
<p>Windows does not expose package temperature to ordinary programs. With
<i>kernel driver based metrics</i> on, the overlay tries LibreHardwareMonitor's
web server on port 8085, then its WMI provider, then ACPI thermal zones. Many
laptops expose none of these, so the field stays <code>--</code> until
LibreHardwareMonitor is running.</p>

<h3>GPU</h3>
<p><b>What you see.</b> 3D engine utilisation, optional GPU temperature, then
video memory in use against total (used value in orange).</p>
<p><b>How it is measured.</b> NVIDIA's NVML library (the same source as
<code>nvidia-smi</code>). Utilisation is the percent of time the graphics engine
was busy. VRAM is bytes allocated on the card, converted to megabytes.
Temperature is the GPU die sensor.</p>

<h3>RAM</h3>
<p>Physical system memory in use versus total installed, in gigabytes.
<i>In use</i> is <code>total - available</code>, matching Task Manager's
"in use" column (it counts cached standby as available, not used).</p>

<h3>DISK</h3>
<p>Read (down arrow) and write (up arrow) throughput in megabytes per second,
summed across every physical disk. Calculated from the change in
<code>read_bytes</code> / <code>write_bytes</code> since the last sample,
divided by elapsed time. It is total machine I/O, not one game's I/O.</p>

<h3>NET</h3>
<p><b>What you see.</b> Download (down arrow) and upload (up arrow) in
<b>megabits per second (Mbps)</b> &mdash; the same unit ISPs use, not megabytes.</p>
<p><b>How it is measured.</b> Windows keeps a running total of bytes received
and sent on every network interface (Wi-Fi, Ethernet, VPN, virtual adapters).
Each sample:</p>
<ul>
  <li>take the new totals minus the previous totals (bytes in that interval)</li>
  <li>multiply by 8 to convert bytes to bits</li>
  <li>divide by 1,000,000 to get megabits</li>
  <li>divide by the elapsed seconds</li>
</ul>
<p>All interfaces are added together, so a file copy over LAN and a game download
both show up. 0.0 Mbps means nothing moved in that interval. This is not ping,
not Wi-Fi signal, and not a per-game traffic counter.</p>
<p>Example: 1 MB of data in one second is about 8 Mbps.</p>

<h3>APP</h3>
<p>The process that owns the focused window. CPU is that process's share of the
whole package (so 100% would mean it filled every core). Memory is its working
set in megabytes, the RAM Windows currently has resident for it.</p>

<h3>CLOCK</h3>
<p>Local system time, hours and minutes, updated on each sample.</p>
"""


class HelpDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Performance monitor numbers")
        self.setObjectName("page")
        self.setStyleSheet(theme.CONTROL_QSS)
        self.resize(560, 640)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setHtml(HELP_HTML)
        browser.setStyleSheet(
            f"QTextBrowser {{ background: {theme.ROW_BG}; color: {theme.TEXT}; "
            f"border: none; border-radius: 3px; padding: 12px; }}"
        )
        layout.addWidget(browser)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        layout.addWidget(close, 0, Qt.AlignRight)
