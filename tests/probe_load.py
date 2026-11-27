"""E32: why does the model take 672 s to load inside mcp_server? mode = main | thread | redirect | redirect-thread"""
import os, sys, threading, time
mode = sys.argv[1]
if "redirect" in mode:
    keep = os.fdopen(os.dup(1), "w"); os.dup2(2, 1); sys.stdout = sys.stderr
else:
    keep = sys.stdout
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "dompilot"))
def load():
    t = time.monotonic()
    from runtime import DEFAULT_CKPT, Runtime
    t1 = time.monotonic()
    Runtime(DEFAULT_CKPT)
    keep.write(f"{mode}: import {t1 - t:.0f} s, load {time.monotonic() - t1:.0f} s\n"); keep.flush()
if "thread" in mode:
    th = threading.Thread(target=load); th.start(); th.join()
else:
    load()
