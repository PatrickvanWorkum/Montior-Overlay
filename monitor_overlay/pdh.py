"""Minimal Performance Data Helper wrapper.

Windows only exposes real boost clocks and the >100% "processor utility" figure
through performance counters, which is also where Task Manager gets them.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

pdh = ctypes.WinDLL("pdh")

PDH_FMT_DOUBLE = 0x00000200
PDH_FMT_NOCAP100 = 0x00008000

PROCESSOR_UTILITY = r"\Processor Information(_Total)\% Processor Utility"
PROCESSOR_PERFORMANCE = r"\Processor Information(_Total)\% Processor Performance"


class _CounterValue(ctypes.Structure):
    _fields_ = [
        ("CStatus", wintypes.DWORD),
        ("_padding", ctypes.c_uint32),
        ("doubleValue", ctypes.c_double),
    ]


class PdhQuery:
    """Collects a fixed set of counters by English path."""

    def __init__(self, paths: dict[str, str]) -> None:
        self._query = ctypes.c_void_p()
        self._counters: dict[str, ctypes.c_void_p] = {}
        self.available = False

        if pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._query)) != 0:
            return
        for name, path in paths.items():
            handle = ctypes.c_void_p()
            if pdh.PdhAddEnglishCounterW(self._query, path, 0, ctypes.byref(handle)) == 0:
                self._counters[name] = handle
        if not self._counters:
            self.close()
            return
        pdh.PdhCollectQueryData(self._query)
        self.available = True

    def collect(self) -> dict[str, float]:
        if not self.available:
            return {}
        if pdh.PdhCollectQueryData(self._query) != 0:
            return {}
        results: dict[str, float] = {}
        for name, handle in self._counters.items():
            value = _CounterValue()
            status = pdh.PdhGetFormattedCounterValue(
                handle, PDH_FMT_DOUBLE | PDH_FMT_NOCAP100, None, ctypes.byref(value)
            )
            if status == 0:
                results[name] = value.doubleValue
        return results

    def close(self) -> None:
        self.available = False
        if self._query:
            pdh.PdhCloseQuery(self._query)
            self._query = ctypes.c_void_p()
