r"""
Phase 9 data: split every Mind2Web train task into short sub-goals (LLM, offline, resumable).

    .venv\Scripts\python dompilot\subgoals.py              (~130 `claude -p` calls, 8 tasks each)
    .venv\Scripts\python dompilot\subgoals.py --limit 16   (try it on 2 batches)

Why: the plan language's `do "<sub-goal>"` should be run by DOMPilot itself (v2), and goal-level
accuracy is v1's weak spot. Sub-goals sit between a whole task ("book a table for 4 at ...")
and one step ("click Find a table"), and give a free "done" signal: the page right after a
sub-goal's last action is a page where that sub-goal is complete.

Output: data/subgoals.jsonl, one line per task:
  {"task_id", "goal", "subgoals": [{"first": 0, "last": 2, "text": "set the pickup location to Boston"}, ...]}
Segments are checked: contiguous, in order, covering every step; bad batches are retried once.
"""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_prep import NUM_TRAIN_FILES, clean, iter_tasks                  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "subgoals.jsonl"
BATCH = 8
SYSTEM = """You split recorded web tasks into short sub-goals.
For each task you get the overall goal and its numbered actions. Group consecutive actions into
sub-goals that a person would name as one small goal, e.g. "set the pickup location to Boston",
"choose March 18 as the date", "search for vegetarian breakfast recipes", "add the item to the cart".
Rules: every action belongs to exactly one sub-goal; sub-goals are contiguous and in order;
1-5 actions each (a single action is fine); write each sub-goal as a short imperative phrase that
names concrete values from the actions (places, dates, names), not element types."""
SCHEMA = {"type": "object", "properties": {"tasks": {"type": "array", "items": {
    "type": "object", "properties": {
        "task": {"type": "integer"},
        "subgoals": {"type": "array", "items": {"type": "object", "properties": {
            "first": {"type": "integer"}, "last": {"type": "integer"}, "text": {"type": "string"}},
            "required": ["first", "last", "text"]}}},
    "required": ["task", "subgoals"]}}}, "required": ["tasks"]}


def ask(prompt: str) -> dict:
    cmd = [shutil.which("claude"), "-p", "--model", "haiku", "--tools", "", "--setting-sources", "local",
           "--strict-mcp-config", "--no-session-persistence", "--output-format", "json",
           "--system-prompt", SYSTEM, "--json-schema", json.dumps(SCHEMA)]
    out = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=300)
    data = json.loads(out.stdout)
    if data.get("is_error") or not data.get("structured_output"):
        raise RuntimeError(str(data.get("result"))[:200])
    return data["structured_output"]


def valid(segs: list, n: int) -> bool:
    if not segs:
        return False
    expect = 0
    for s in segs:
        if s["first"] != expect or s["last"] < s["first"] or not s["text"].strip():
            return False
        expect = s["last"] + 1
    return expect == n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="stop after this many tasks (for a try)")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    done = {json.loads(l)["task_id"] for l in open(OUT, encoding="utf-8")} if OUT.exists() else set()
    print(f"{len(done)} tasks already split", flush=True)

    def tasks():
        for n in range(NUM_TRAIN_FILES):
            for t in iter_tasks(f"data/train/train_{n}.json"):
                if t["annotation_id"] not in done:
                    yield {"task_id": t["annotation_id"], "goal": clean(t["confirmed_task"]),
                           "actions": [clean(a) for a in t["action_reprs"]]}

    batch, count, bad = [], 0, 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "a", encoding="utf-8") as f:
        for t in tasks():
            batch.append(t)
            if len(batch) < BATCH:
                continue
            count, bad = flush(batch, f, count, bad)
            batch = []
            if args.limit and count >= args.limit:
                break
        if batch and not (args.limit and count >= args.limit):
            count, bad = flush(batch, f, count, bad)
    print(f"done: {count} tasks written this run, {bad} skipped (invalid twice)")


def flush(batch, f, count, bad):
    prompt = "\n\n".join(f"Task {i}: {t['goal']}\nActions:\n" + "\n".join(f"  {k}. {a}" for k, a in enumerate(t["actions"]))
                         for i, t in enumerate(batch))
    todo = dict(enumerate(batch))
    for attempt in range(2):
        try:
            res = ask("\n\n".join(p for i, p in enumerate(prompt.split("\n\n")) if i in todo) if attempt else prompt)
        except Exception as e:
            print(f"  call failed: {e}", flush=True)
            continue
        for item in res.get("tasks", []):
            t = todo.get(item.get("task"))
            if t is not None and valid(item["subgoals"], len(t["actions"])):
                f.write(json.dumps({"task_id": t["task_id"], "goal": t["goal"], "subgoals": item["subgoals"]}) + "\n")
                del todo[item["task"]]
                count += 1
        f.flush()
        if not todo:
            break
    bad += len(todo)
    print(f"  {count} tasks split" + (f" ({len(todo)} invalid in this batch)" if todo else ""), flush=True)
    return count, bad


if __name__ == "__main__":
    main()
