from collections import deque
from dataclasses import dataclass
from math import ceil
from statistics import fmean
from threading import Lock
from time import perf_counter_ns, process_time

WINDOW_NS = 4_000_000_000


@dataclass(frozen=True)
class Latency:
    count: int
    mean: float | None = None
    p50: float | None = None
    p95: float | None = None
    p99: float | None = None


def latency(values) -> Latency:
    ordered = sorted(values)
    if not ordered:
        return Latency(0)

    def percentile(fraction):
        return ordered[ceil(len(ordered) * fraction) - 1]

    return Latency(len(ordered), fmean(ordered), percentile(0.5),
                   percentile(0.95), percentile(0.99))


def resident_bytes() -> int | None:
    try:
        import psutil
    except ImportError:
        import sys

        if sys.platform != "win32":
            return None
        import ctypes as c
        from ctypes import wintypes as w

        class MemoryCounters(c.Structure):
            _fields_ = [("size", w.DWORD), ("faults", w.DWORD)] + [
                (name, c.c_size_t) for name in (
                    "peak_working_set", "working_set", "peak_paged", "paged",
                    "peak_nonpaged", "nonpaged", "pagefile", "peak_pagefile"
                )
            ]

        get_process = c.windll.kernel32.GetCurrentProcess
        get_process.restype = w.HANDLE
        get_memory = c.windll.psapi.GetProcessMemoryInfo
        get_memory.argtypes = (w.HANDLE, c.POINTER(MemoryCounters), w.DWORD)
        counters = MemoryCounters()
        counters.size = c.sizeof(counters)
        if get_memory(get_process(), c.byref(counters), counters.size):
            return counters.working_set
        return None
    return psutil.Process().memory_info().rss


class ProcessMeter:
    def __init__(self):
        self.previous_wall = perf_counter_ns()
        self.previous_cpu = process_time()

    def sample(self):
        wall, cpu = perf_counter_ns(), process_time()
        elapsed = (wall - self.previous_wall) * 1e-9
        percent = (cpu - self.previous_cpu) * 100 / elapsed if elapsed > 0 else 0
        self.previous_wall, self.previous_cpu = wall, cpu
        return percent, resident_bytes()


class Telemetry:
    def __init__(self):
        self._lock = Lock()
        self.reset()

    def reset(self):
        with self._lock:
            self.started = perf_counter_ns()
            self.captures = deque(maxlen=512)
            self.tracking = deque(maxlen=512)
            self.renders = deque(maxlen=512)
            self.detected = False
            self.skipped = 0
            self.delivery_drops = 0

    def captured(self, time_ns):
        with self._lock:
            self.captures.append(time_ns)

    def tracked(self, now, model_ms, process_ms, detected, skipped):
        with self._lock:
            self.tracking.append((now, model_ms, process_ms))
            self.detected = detected
            self.skipped += skipped

    def rendered(self, time_ns):
        with self._lock:
            self.renders.append(time_ns)

    def delivery_dropped(self, count):
        with self._lock:
            self.delivery_drops += count

    def snapshot(self):
        time_ns = perf_counter_ns()
        with self._lock:
            cutoff = max(self.started, time_ns - WINDOW_NS)
            span = max(0.1, (time_ns - cutoff) * 1e-9)
            captures = sum(t >= cutoff for t in self.captures)
            renders = sum(t >= cutoff for t in self.renders)
            tracking = [sample for sample in self.tracking if sample[0] >= cutoff]
            skipped, dropped, detected = self.skipped, self.delivery_drops, self.detected
        return {
            "capture_fps": captures / span, "tracking_fps": len(tracking) / span,
            "render_fps": renders / span, "model": latency(s[1] for s in tracking),
            "processing": latency(s[2] for s in tracking), "skipped": skipped,
            "delivery_drops": dropped, "detected": detected,
        }
