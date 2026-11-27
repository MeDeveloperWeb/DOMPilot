r"""
Free RAM and CPU load on Windows without extra packages (ctypes: GlobalMemoryStatusEx, GetSystemTimes).
Prakash's laptop shuts down when every core runs flat out, and RAM is shared with his browser, so long jobs
check these before each run (bench/run.py) and a watcher logs them.

    .venv\Scripts\python dompilot\resources.py --watch            (one line per sample; alerts start with "ALERT")
    .venv\Scripts\python dompilot\resources.py --watch --alerts-only --log runs\resources.csv
"""

import argparse
import ctypes
import sys
import time
from ctypes import wintypes


class _MemStatus(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def ram_gb() -> tuple[float, float]:
    """(free, total) physical RAM in GB."""
    m = _MemStatus()
    m.dwLength = ctypes.sizeof(_MemStatus)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullAvailPhys / 2 ** 30, m.ullTotalPhys / 2 ** 30


def _times() -> tuple[int, int]:
    idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
    v = lambda ft: (ft.dwHighDateTime << 32) | ft.dwLowDateTime        # noqa: E731
    return v(idle), v(kernel) + v(user)                                   # kernel time includes idle


def cpu_percent(interval: float = 1.0) -> float:
    i0, t0 = _times()
    time.sleep(interval)
    i1, t1 = _times()
    busy = (t1 - t0) - (i1 - i0)
    return 100.0 * busy / max(1, t1 - t0)


def wait_for(min_free_gb: float = 2.5, max_cpu: float = 80.0, say=print, max_wait_s: float = 900) -> None:
    """Block until there is room for another heavy run (or max_wait_s passed)."""
    t0 = time.monotonic()
    while True:
        free, _ = ram_gb()
        cpu = cpu_percent(2.0)
        if free >= min_free_gb and cpu <= max_cpu:
            return
        if time.monotonic() - t0 > max_wait_s:
            say(f"resources still tight after {max_wait_s:.0f} s (free RAM {free:.1f} GB, CPU {cpu:.0f}%) - going on")
            return
        say(f"waiting for resources: free RAM {free:.1f} GB (need {min_free_gb}), CPU {cpu:.0f}% (max {max_cpu})")
        time.sleep(15)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--every", type=float, default=15.0)
    ap.add_argument("--min-free-gb", type=float, default=2.0)
    ap.add_argument("--max-cpu", type=float, default=85.0, help="alert when the CPU stays above this for 3 samples")
    ap.add_argument("--alerts-only", action="store_true")
    ap.add_argument("--log", help="append every sample to this CSV")
    args = ap.parse_args()
    if not args.watch:
        free, total = ram_gb()
        print(f"RAM free {free:.1f} of {total:.1f} GB | CPU {cpu_percent():.0f}%")
        return
    hot = 0
    while True:
        cpu = cpu_percent(min(3.0, args.every))
        free, total = ram_gb()
        hot = hot + 1 if cpu > args.max_cpu else 0
        stamp = time.strftime("%H:%M:%S")
        if args.log:
            with open(args.log, "a", encoding="utf-8") as f:
                f.write(f"{stamp},{free:.2f},{cpu:.0f}\n")
        alert = []
        if free < args.min_free_gb:
            alert.append(f"free RAM {free:.1f} GB < {args.min_free_gb}")
        if hot >= 3:
            alert.append(f"CPU {cpu:.0f}% for {hot} samples")
        if alert:
            print(f"ALERT {stamp}: " + "; ".join(alert), flush=True)
        elif not args.alerts_only:
            print(f"{stamp} RAM free {free:.1f}/{total:.1f} GB | CPU {cpu:.0f}%", flush=True)
        sys.stdout.flush()
        time.sleep(max(0.0, args.every - min(3.0, args.every)))


if __name__ == "__main__":
    main()
