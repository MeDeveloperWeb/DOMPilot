r"""
DOMPilot benchmark runner (RESEARCH E33+): the hard task suite in bench/public and bench/local.

    .venv\Scripts\python bench\run.py --suite all --mode sequence --tag baseline
    .venv\Scripts\python bench\run.py --suite local --tasks shop-checkout,admin-delete-row --mode cold

Modes (per task):
  cold      the goal once, with an empty site memory (first visit)
  sequence  cold goal -> the SAME goal again (warm) -> each variant goal (same kind, new values): the learning curve
Each run: verified (the task's check), status, LLM calls, actions, seconds, DOMPilot ms, step log.
Results: bench/results/<tag>.json (+ a summary printed and saved as <tag>.md).

One run at a time (one browser, one Laya model; Prakash's laptop shuts down when every core is busy).
Memory isolation: DOMPILOT_MEMORY_DIR points the site memory at bench/results/<tag>_memory/ (wiped at the start of a
task's sequence when --fresh-memory, the default), so runs never learn from each other unless that is the point.
"""

import argparse
import json
import os
import re
import shutil
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "bench"
RESULTS = BENCH / "results"
sys.path.insert(0, str(ROOT / "dompilot"))


# ----------------------------------------------------------------------------- tasks

def load_tasks(suite: str, port: int | None) -> list[dict]:
    out = []
    for name in (["public", "local"] if suite == "all" else [suite]):
        f = BENCH / name / "tasks.json"
        if not f.exists():
            print(f"(no {f})")
            continue
        for t in json.loads(f.read_text(encoding="utf-8")):
            t = dict(t, suite=name)
            if name == "local":
                t = json.loads(json.dumps(t).replace("{port}", str(port)))
            out.append(t)
    return out


def serve_local():
    """The local apps through bench/local/serve.py: SPA fallback (client routes like /admin/users serve the app's
    index.html - a plain static server answers 404 there) and IPv4 + IPv6 loopback (Chromium may try ::1 first)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("bench_local_serve", BENCH / "local" / "serve.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    servers, port = mod.start(0, quiet=True)
    return port, (mod, servers)


# ----------------------------------------------------------------------------- checks

def page_text(page, frames: bool) -> str:
    texts = []
    for f in (page.frames if frames else [page.main_frame]):
        try:
            texts.append(f.inner_text("body", timeout=3000))
        except Exception:
            pass
    return " ".join(" ".join(texts).split())


def check(page, visited: list[str], c: dict) -> bool:
    kind, value = c.get("type"), c.get("value", "")
    if kind == "url_contains":
        return value in page.url
    if kind == "url_regex":
        return re.search(value, page.url) is not None
    if kind in ("text_present", "text_absent"):
        found = value.lower() in page_text(page, c.get("frames", False)).lower()
        return found if kind == "text_present" else not found
    if kind == "js":
        return bool(page.evaluate(f"() => Boolean({value})"))
    if kind == "visited_distinct":
        return len({u for u in visited if re.search(value, u)}) >= int(c.get("min", 1))
    raise ValueError(f"unknown check type {kind!r}")


# ----------------------------------------------------------------------------- runs

def run_one(rt, url: str, goal: str, chk: dict, max_actions: int, max_llm: int) -> dict:
    from plan_run import run_task
    visited, log, holder = [], [], {}

    def hook(page):
        page.on("framenavigated", lambda f: visited.append(f.url) if f == page.main_frame else None)

    def verify(page):
        holder["final_url"] = page.url
        try:
            holder["ok"] = check(page, visited, chk)
        except Exception as e:
            holder["ok"], holder["check_error"] = False, f"{type(e).__name__}: {e}"
        return holder["ok"]

    t0 = time.perf_counter()
    try:
        r = run_task(url, goal, rt=rt, verify=verify, on_page=hook, max_actions=max_actions, max_llm=max_llm,
                     say=log.append, allow_irreversible=True)
        s = r["stats"]
        row = {"status": r["status"], "message": r["message"][:300], "llm_calls": s["llm_calls"],
               "llm_s": round(s["llm_s"], 1), "actions": s["actions"], "fast": s["fast"], "slow": s["slow"],
               "patches": s["patches"], "reports": s["reports"], "expansions": s["expansions"],
               "dompilot_s": round(s["dompilot_ms"] / 1000, 1), "memory": r.get("memory")}
    except Exception as e:
        row = {"status": "error", "message": f"{type(e).__name__}: {e}"[:300], "llm_calls": None}
    row.update(verified=bool(holder.get("ok")), seconds=round(time.perf_counter() - t0, 1),
               final_url=holder.get("final_url"), check_error=holder.get("check_error"), log=log, visited=visited[:60])
    return row


def summarize(rows: list[dict]) -> str:
    lines = ["| phase | runs | verified | LLM calls / run (mean) | runs with <= 1 call | s / run (median) |",
             "|---|---|---|---|---|---|"]
    for ph in ("cold", "warm", "variant"):
        rs = [r for r in rows if r["phase"] == ph]
        if not rs:
            continue
        calls = [r["llm_calls"] for r in rs if r["llm_calls"] is not None]
        lines.append(f"| {ph} | {len(rs)} | {sum(r['verified'] for r in rs)}/{len(rs)} | "
                     f"{statistics.mean(calls) if calls else float('nan'):.2f} | "
                     f"{sum(1 for c in calls if c <= 1)}/{len(rs)} | {statistics.median(r['seconds'] for r in rs):.0f} |")
    by_cat = {}
    for r in rows:
        if r["phase"] == "cold":
            by_cat.setdefault(r["category"], []).append(r)
    lines += ["", "| category (cold) | verified | LLM calls (mean) |", "|---|---|---|"]
    for cat, rs in sorted(by_cat.items()):
        calls = [r["llm_calls"] for r in rs if r["llm_calls"] is not None]
        lines.append(f"| {cat} | {sum(r['verified'] for r in rs)}/{len(rs)} | {statistics.mean(calls) if calls else 0:.2f} |")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="DOMPilot benchmark")
    ap.add_argument("--suite", default="all", choices=["all", "public", "local"])
    ap.add_argument("--mode", default="sequence", choices=["cold", "sequence"])
    ap.add_argument("--tasks", help="comma-separated task ids (default: all)")
    ap.add_argument("--categories", help="comma-separated categories")
    ap.add_argument("--max-difficulty", type=int, default=5)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--max-actions", type=int, default=30)
    ap.add_argument("--max-llm", type=int, default=12)
    ap.add_argument("--keep-memory", action="store_true", help="do not wipe the site memory between tasks")
    ap.add_argument("--resume", action="store_true", help="skip runs already in bench/results/<tag>.json")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    RESULTS.mkdir(parents=True, exist_ok=True)
    out_json, out_md = RESULTS / f"{args.tag}.json", RESULTS / f"{args.tag}.md"
    mem_dir = RESULTS / f"{args.tag}_memory"
    os.environ["DOMPILOT_MEMORY_DIR"] = str(mem_dir)             # memory.py reads it (when present)
    port, httpd = serve_local()
    tasks = load_tasks(args.suite, port)
    if args.tasks:
        want = set(args.tasks.split(","))
        tasks = [t for t in tasks if t["id"] in want]
    if args.categories:
        cats = set(args.categories.split(","))
        tasks = [t for t in tasks if t["category"] in cats]
    tasks = [t for t in tasks if t.get("difficulty", 3) <= args.max_difficulty]
    rows = json.loads(out_json.read_text(encoding="utf-8")) if args.resume and out_json.exists() else []
    done = {(r["id"], r["phase"], r["goal"]) for r in rows}
    print(f"{len(tasks)} tasks, mode {args.mode}, local apps on port {port}, memory {mem_dir}", flush=True)

    from resources import wait_for
    from runtime import DEFAULT_CKPT, Runtime
    rt = Runtime(DEFAULT_CKPT)
    for t in tasks:
        if not args.keep_memory and mem_dir.exists() and not args.resume:
            shutil.rmtree(mem_dir)
        runs = [("cold", t["goal"], t["check"])]
        if args.mode == "sequence":
            runs.append(("warm", t["goal"], t["check"]))
            for g, c in zip(t.get("variants", []), t.get("variant_checks", [])):
                runs.append(("variant", g, c))
        for phase, goal, chk in runs:
            if (t["id"], phase, goal) in done:
                continue
            wait_for(min_free_gb=2.5, max_cpu=75, say=lambda m: print("   ", m, flush=True))   # laptop safety
            row = run_one(rt, t["url"], goal, chk, args.max_actions, args.max_llm)
            row.update(id=t["id"], suite=t["suite"], category=t["category"], difficulty=t.get("difficulty"),
                       phase=phase, goal=goal)
            rows.append(row)
            print(f"{t['id']:32} {phase:7} {'PASS' if row['verified'] else 'FAIL'} | calls {row['llm_calls']} | "
                  f"{row['seconds']:5.1f} s | {row['status']}: {row['message'][:70]}", flush=True)
            out_json.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    md = summarize(rows)
    out_md.write_text(md + "\n", encoding="utf-8")
    print("\n" + md)
    httpd[0].stop(httpd[1])


if __name__ == "__main__":
    main()
