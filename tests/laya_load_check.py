r"""RESEARCH E36: the real laya-browser checkpoint through the old and the new loader - load time, peak memory, and
whether the logits on 3 fixed requests (tests/laya_tiny.REQUESTS) are bit-identical.

    set DOMPILOT_THREADS=2
    .venv\Scripts\python tests\laya_load_check.py              # old, then new, one process each (never both at once)

Each loader runs in its own process, because peak memory is per process. Windows only (GetProcessMemoryInfo):
peak working set (RAM touched, file pages included) and peak private bytes (memory the process itself allocated).
"""
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CKPT = ROOT / "checkpoints" / "laya-browser"


class _Counters(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t)]


def memory_gb():
    """(working set, peak working set, private, peak private) of this process, in GB."""
    c = _Counters()
    c.cb = ctypes.sizeof(c)
    k32 = ctypes.WinDLL("kernel32")
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Counters), wintypes.DWORD]
    k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb)
    g = 1024 ** 3
    return c.WorkingSetSize / g, c.PeakWorkingSetSize / g, c.PagefileUsage / g, c.PeakPagefileUsage / g


def child(which: str, out: Path):
    t0 = time.perf_counter()
    sys.path.insert(0, str(ROOT / "dompilot"))
    sys.path.insert(0, str(ROOT / "tests"))
    import torch
    from laya_adapter import make_page
    from laya_model import build_request, load_laya
    from laya_tiny import REQUESTS, old_load_laya
    t_import = time.perf_counter() - t0
    before = memory_gb()
    threads = int(os.environ.get("DOMPILOT_THREADS", "2"))
    t1 = time.perf_counter()
    model = old_load_laya(CKPT, threads) if which == "old" else load_laya(CKPT, threads, int8=False)
    t_load = time.perf_counter() - t1
    after = memory_gb()
    model.cache_size = 0
    logits = []
    for q in REQUESTS:
        state, questions, _, _ = build_request(make_page(q["items"], q["url"], q["title"], q["text"]), q["goal"], [],
                                               model.config.page_text_chars)
        ans = model.predict(state, questions)
        logits.append({qid: {k: float(v).hex() for k, v in a["logits"].items()} for qid, a in ans.items()})
    out.write_text(json.dumps({"loader": which, "import_s": round(t_import, 1), "load_s": round(t_load, 1),
                               "threads": torch.get_num_threads(), "before": before, "after": after,
                               "final": memory_gb(), "logits": logits}), encoding="utf-8")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="laya_load_"))
    runs = {}
    for which in ("old", "new"):
        out = tmp / f"{which}.json"
        subprocess.run([sys.executable, __file__, "--child", which, str(out)], check=True)
        runs[which] = json.loads(out.read_text(encoding="utf-8"))
    print(f"{'loader':7} {'import s':>8} {'load s':>7} {'RSS after load':>15} {'peak RSS':>9} {'private after':>14} {'peak private':>13}")
    for w, r in runs.items():
        print(f"{w:7} {r['import_s']:8.1f} {r['load_s']:7.1f} {r['after'][0]:13.2f} GB {r['final'][1]:6.2f} GB "
              f"{r['after'][2]:11.2f} GB {r['final'][3]:10.2f} GB   (before load: RSS {r['before'][0]:.2f}, private {r['before'][2]:.2f})")
    same = runs["old"]["logits"] == runs["new"]["logits"]
    n = sum(len(a) for q in runs["old"]["logits"] for a in q.values())
    print(f"logits on {len(runs['old']['logits'])} requests ({n} option scores): {'bit-identical' if same else 'DIFFERENT'}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        child(sys.argv[2], Path(sys.argv[3]))
    else:
        main()
