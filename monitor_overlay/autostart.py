"""Start with Windows, and getting the elevation that PresentMon needs.

Two mechanisms, because they have different trade-offs:

* A `HKCU\\...\\Run` value starts the app unelevated with no setup cost.
* A scheduled task with "highest available" run level starts it elevated at logon
  *without* a UAC prompt, which is the only way to have working FPS on boot. Creating
  the task itself needs elevation once.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import tempfile
import winreg
from pathlib import Path

_CREATE_NO_WINDOW = 0x08000000
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "MonitorOverlay"
TASK_NAME = "MonitorOverlay"


def is_elevated() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def current_user() -> str:
    domain = os.environ.get("USERDOMAIN", "")
    user = os.environ.get("USERNAME", "")
    return f"{domain}\\{user}" if domain else user


def launch_command() -> tuple[str, list[str]]:
    """The (executable, arguments) that starts this installation in the tray."""
    if getattr(sys, "frozen", False):
        return sys.executable, ["--tray"]
    packaged = Path(__file__).resolve().parents[1] / "Monitor Overlay" / "Monitor Overlay.exe"
    if packaged.is_file():
        return str(packaged), ["--tray"]
    interpreter = Path(sys.executable)
    windowless = interpreter.with_name("pythonw.exe")
    runner = windowless if windowless.exists() else interpreter
    entry = Path(__file__).resolve().parents[1] / "launch.py"
    return str(runner), [str(entry), "--tray"]


def _quote(arguments: list[str]) -> str:
    return " ".join(f'"{arg}"' if " " in arg else arg for arg in arguments)


def run_elevated(executable: str, arguments: list[str]) -> bool:
    """Ask for elevation through UAC. True only means the prompt was accepted."""
    try:
        result = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", executable, _quote(arguments), None, 1
        )
    except Exception:
        return False
    return int(result) > 32


def restart_elevated() -> bool:
    executable, arguments = launch_command()
    return run_elevated(executable, arguments)


# -- HKCU Run -----------------------------------------------------------------
def _registry_value() -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, VALUE_NAME)[0]
    except OSError:
        return None


def _set_registry(enabled: bool) -> None:
    if enabled:
        executable, arguments = launch_command()
        command = _quote([executable, *arguments])
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command)
    else:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, VALUE_NAME)
        except OSError:
            pass


# -- Scheduled task -----------------------------------------------------------
def _task_exists() -> bool:
    try:
        result = subprocess.run(
            ["schtasks", "/Query", "/TN", TASK_NAME],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=_CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def _task_xml() -> str:
    executable, arguments = launch_command()
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Starts Monitor Overlay elevated at logon.</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{current_user()}</UserId>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{current_user()}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>HighestAvailable</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>false</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>5</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{executable}</Command>
      <Arguments>{_quote(arguments)}</Arguments>
    </Exec>
  </Actions>
</Task>
"""


def _run_schtasks(arguments: list[str]) -> bool:
    """Run schtasks directly when elevated, otherwise through a UAC prompt."""
    if is_elevated():
        try:
            result = subprocess.run(
                ["schtasks", *arguments],
                capture_output=True,
                text=True,
                timeout=20,
                creationflags=_CREATE_NO_WINDOW,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return result.returncode == 0
    return run_elevated("schtasks.exe", arguments)


def _set_task(enabled: bool) -> bool:
    if not enabled:
        if not _task_exists():
            return True
        return _run_schtasks(["/Delete", "/TN", TASK_NAME, "/F"])

    path = Path(tempfile.gettempdir()) / "MonitorOverlayTask.xml"
    path.write_text(_task_xml(), encoding="utf-16")
    return _run_schtasks(["/Create", "/TN", TASK_NAME, "/XML", str(path), "/F"])


# -- Combined -----------------------------------------------------------------
def state() -> tuple[bool, bool]:
    """Return (starts with Windows, starts elevated)."""
    if _task_exists():
        return True, True
    return _registry_value() is not None, False


def apply(enabled: bool, elevated: bool) -> str:
    """Make the requested autostart arrangement true. Returns a status message."""
    if not enabled:
        _set_registry(False)
        _set_task(False)
        return "Monitor Overlay will not start with Windows."

    if elevated:
        _set_registry(False)
        if _set_task(True):
            return "Scheduled an elevated start at logon."
        return "Could not create the scheduled task; elevation was declined."

    _set_task(False)
    _set_registry(True)
    return "Monitor Overlay will start with Windows."


def add_to_performance_log_users() -> bool:
    """One-off alternative to running elevated, so PresentMon works unelevated."""
    arguments = ["localgroup", "Performance Log Users", current_user(), "/add"]
    if is_elevated():
        try:
            result = subprocess.run(
                ["net", *arguments],
                capture_output=True,
                text=True,
                timeout=20,
                creationflags=_CREATE_NO_WINDOW,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return result.returncode == 0
    return run_elevated("net.exe", arguments)
