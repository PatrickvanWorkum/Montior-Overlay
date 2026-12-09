"""CPU utilisation, clocks and per-core load."""

from __future__ import annotations

import psutil

from pdh import PROCESSOR_PERFORMANCE, PROCESSOR_UTILITY, PdhQuery


class CpuProvider:
    def __init__(self) -> None:
        self.base_ghz = 0.0
        self.core_count = psutil.cpu_count(logical=True) or 1
        self.effective_peak = 0.0
        self.ghz_peak = 0.0
        self._pdh: PdhQuery | None = None
        self._ready = False

    def ensure(self) -> None:
        if self._ready:
            return
        self._ready = True
        # Prime the counter so the next read measures a real interval.
        psutil.cpu_percent(percpu=True)
        self.base_ghz = self._base_ghz()
        self._pdh = PdhQuery(
            {"utility": PROCESSOR_UTILITY, "performance": PROCESSOR_PERFORMANCE}
        )

    @staticmethod
    def _base_ghz() -> float:
        try:
            freq = psutil.cpu_freq()
        except (OSError, RuntimeError):
            return 0.0
        # On Windows psutil reports the nameplate (non-boost) clock as `max`.
        return (freq.max or freq.current or 0.0) / 1000.0

    def reset_peaks(self) -> None:
        self.effective_peak = 0.0
        self.ghz_peak = 0.0

    def discard_interval(self) -> None:
        """Drop a gap so the next read is one normal sample, not the time spent paused."""
        self.ensure()
        psutil.cpu_percent(percpu=True)
        if self._pdh is not None:
            self._pdh.collect()

    def read(self) -> dict:
        self.ensure()
        assert self._pdh is not None
        cores = psutil.cpu_percent(percpu=True)
        total = sum(cores) / len(cores) if cores else 0.0
        counters = self._pdh.collect()

        ghz = None
        performance = counters.get("performance")
        if performance is not None and self.base_ghz:
            ghz = self.base_ghz * performance / 100.0
        else:
            try:
                freq = psutil.cpu_freq()
                if freq and freq.current:
                    ghz = freq.current / 1000.0
            except (OSError, RuntimeError):
                ghz = None
        if ghz:
            self.ghz_peak = max(self.ghz_peak, ghz)

        # Steam's second CPU figure can exceed 100%: it is load measured against the
        # nameplate clock, so boosting cores push it past 100. That is the same
        # "processor utility" counter Task Manager reports.
        effective = counters.get("utility")
        if effective is None:
            effective = total * (ghz / self.base_ghz) if ghz and self.base_ghz else total
        self.effective_peak = max(self.effective_peak, effective)

        return {
            "cpu_total": total,
            "cpu_cores": cores,
            "cpu_ghz": ghz,
            "cpu_ghz_peak": self.ghz_peak or None,
            "cpu_effective_peak": self.effective_peak,
        }

    def close(self) -> None:
        if self._pdh is not None:
            self._pdh.close()
