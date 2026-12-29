"""macOS memory measurement.

RSS under-reports Metal allocations and swapped pages, so processes are measured
by physical footprint, the figure Activity Monitor shows.
"""
from __future__ import annotations

import ctypes
import subprocess
import threading
from dataclasses import asdict, dataclass

import psutil

GIB = 1024**3
PRESSURE = {1: "normal", 2: "elevated", 4: "critical"}


class _RUsageV0(ctypes.Structure):
    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [
        (name, ctypes.c_uint64)
        for name in (
            "user_time", "system_time", "pkg_idle_wkups", "interrupt_wkups", "pageins",
            "wired_size", "resident_size", "phys_footprint", "start_abstime", "exit_abstime",
        )
    ]


_libproc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)


def process_footprint(pid: int) -> int:
    info = _RUsageV0()
    if _libproc.proc_pid_rusage(pid, 0, ctypes.byref(info)) != 0:
        raise ProcessLookupError(pid)
    return info.phys_footprint


def tree_footprint(pid: int) -> int:
    try:
        root = psutil.Process(pid)
        pids = [pid, *(c.pid for c in root.children(recursive=True))]
    except psutil.NoSuchProcess:
        return 0
    total = 0
    for p in pids:
        try:
            total += process_footprint(p)
        except ProcessLookupError:
            pass  # exited between listing and measuring
    return total


def pressure_level() -> str:
    raw = subprocess.check_output(
        ["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"], text=True
    )
    return PRESSURE.get(int(raw), "unknown")


@dataclass(frozen=True)
class MemorySnapshot:
    pressure: str
    available_gib: float
    swap_used_gib: float
    process_gib: float

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def snapshot(pid: int | None = None) -> MemorySnapshot:
    return MemorySnapshot(
        pressure=pressure_level(),
        available_gib=round(psutil.virtual_memory().available / GIB, 2),
        swap_used_gib=round(psutil.swap_memory().used / GIB, 2),
        process_gib=round(tree_footprint(pid) / GIB, 2) if pid else 0.0,
    )


class PeakSampler:
    """Records the worst memory state seen while the context is open."""

    def __init__(self, pid: int, interval: float = 0.5):
        self._pid = pid
        self._interval = interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self.samples: list[MemorySnapshot] = []

    def __enter__(self) -> PeakSampler:
        self.samples.append(snapshot(self._pid))
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join()
        self.samples.append(snapshot(self._pid))

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            self.samples.append(snapshot(self._pid))

    def summary(self) -> dict[str, object]:
        order = ["normal", "unknown", "elevated", "critical"]
        return {
            "peak_process_gib": max(s.process_gib for s in self.samples),
            "end_process_gib": self.samples[-1].process_gib,
            "min_available_gib": min(s.available_gib for s in self.samples),
            "peak_swap_gib": max(s.swap_used_gib for s in self.samples),
            "swap_growth_gib": round(
                self.samples[-1].swap_used_gib - self.samples[0].swap_used_gib, 2),
            "worst_pressure": max((s.pressure for s in self.samples), key=order.index),
        }
