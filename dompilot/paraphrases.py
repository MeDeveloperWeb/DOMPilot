r"""
H25 data: how would a planner phrase each Mind2Web step? (LLM, offline, resumable)

    .venv\Scripts\python dompilot\paraphrases.py              (~290 `claude -p` calls, 25 steps each)
    .venv\Scripts\python dompilot\paraphrases.py --limit 50   (try it)

Why (RESEARCH E25): DOMPilot is right on exact labels but weak on the way planners actually talk
("type X into the playlist name field" for a box labelled "Choose a title"; "click Save" for
"Save to playlist"). For every step, the LLM writes 2 commands that refer to the element the way a
person or planner might — by its function, a shorter or longer form of its label, a synonym — and
keeps any text to type/select EXACTLY. Commands without the exact value are dropped.

Output: data/paraphrases.jsonl  {"task_id", "step", "paras": [str, str]}
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_prep import NUM_TRAIN_FILES, REPR_RE, clean, iter_tasks          # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "paraphrases.jsonl"
BATCH = 25
SYSTEM = """You write browser commands the way a planner or a person would say them.
For each recorded action you get the user's overall goal and the action: the element's role and
its visible label, the operation (CLICK / TYPE / SELECT) and the value.
Write 2 different short commands for that one action. Refer to the element the way people do:
by what it does ("the search box", "the login button", "the field for the title"), a shorter or
longer form of the label, or a common synonym - not always by repeating the label word for word.
Rules: one action per command; for TYPE and SELECT include the value EXACTLY as given (same
letters); never add steps; never mention element numbers; 3-14 words each."""
SCHEMA = {"type": "object", "properties": {"items": {"type": "array", "items": {
    "type": "object", "properties": {"id": {"type": "integer"},
                                     "commands": {"type": "array", "items": {"type": "string"}}},
    "required": ["id", "commands"]}}}, "required": ["items"]}


def ask(prompt: str) -> dict:
    cmd = [shutil.which("claude"), "-p", "--model", "haiku", "--tools", "", "--setting-sources", "local",
           "--strict-mcp-config", "--no-session-persistence", "--output-format", "json",
           "--system-prompt", SYSTEM, "--json-schema", json.dumps(SCHEMA)]
    out = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=300)
    data = json.loads(out.stdout)
    if data.get("is_error") or not data.get("structured_output"):
        raise RuntimeError(str(data.get("result"))[:200])
    return data["structured_output"]


def steps():
    for n in range(NUM_TRAIN_FILES):
        for t in iter_tasks(f"data/train/train_{n}.json"):
            for i, (act, rep) in enumerate(zip(t["actions"], t["action_reprs"])):
                m = REPR_RE.match(clean(rep))
                if not m:
                    continue
                op = act["operation"]["op"]
                yield {"task_id": t["annotation_id"], "step": i, "goal": clean(t["confirmed_task"]),
                       "role": clean(m.group("role")), "label": clean(m.group("label"))[:80], "op": op,
                       "value": act["operation"]["value"] if op in ("TYPE", "SELECT") else ""}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--shard", default="0/1", help="k/n: this process does every n-th step (parallel runs)")
    ap.add_argument("--merge", action="store_true", help="merge shard files into data/paraphrases.jsonl")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.merge:
        return merge()
    k, n = map(int, args.shard.split("/"))
    out = OUT if n == 1 else OUT.with_name(f"paraphrases.part{k}.jsonl")
    done = set()
    for f in [OUT] + sorted(OUT.parent.glob("paraphrases.part*.jsonl")):
        if f.exists():
            done |= {(json.loads(l)["task_id"], json.loads(l)["step"]) for l in open(f, encoding="utf-8")}
    todo = [s for i, s in enumerate(steps()) if i % n == k and (s["task_id"], s["step"]) not in done and s["label"]]
    if args.limit:
        todo = todo[:args.limit]
    print(f"{len(done)} done, {len(todo)} to go", flush=True)
    kept = dropped = 0
    with open(out, "a", encoding="utf-8") as f:
        for b in range(0, len(todo), BATCH):
            batch = todo[b:b + BATCH]
            prompt = "\n".join(f'{k}. goal: {s["goal"][:120]} | element: {s["role"]} "{s["label"]}" | {s["op"]}'
                               + (f' value: "{s["value"]}"' if s["value"] else "") for k, s in enumerate(batch))
            try:
                res = ask(prompt)
            except Exception as e:
                print(f"  call failed: {e}", flush=True)
                continue
            for item in res.get("items", []):
                if not 0 <= item.get("id", -1) < len(batch):
                    continue
                s = batch[item["id"]]
                paras = [c.strip() for c in item.get("commands", []) if c.strip()]
                if s["value"]:      # the value must be copyable from the command (value span head)
                    paras = [c for c in paras if s["value"].lower() in c.lower()]
                paras = [c for c in paras if not re.search(r"\[\d+\]|\belement \d+", c)][:2]
                if paras:
                    f.write(json.dumps({"task_id": s["task_id"], "step": s["step"], "paras": paras}) + "\n")
                    kept += 1
                else:
                    dropped += 1
            f.flush()
            print(f"  {b + len(batch)}/{len(todo)} steps | kept {kept} dropped {dropped}", flush=True)


def merge() -> None:
    rows = {}
    for f in [OUT] + sorted(OUT.parent.glob("paraphrases.part*.jsonl")):
        if f.exists():
            for line in open(f, encoding="utf-8"):
                r = json.loads(line)
                rows[(r["task_id"], r["step"])] = r
    with open(OUT, "w", encoding="utf-8") as f:
        for r in rows.values():
            f.write(json.dumps(r) + "\n")
    print(f"merged {len(rows)} steps into {OUT}")


if __name__ == "__main__":
    main()
