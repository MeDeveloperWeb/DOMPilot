r"""
Laya fine-tune data (RESEARCH H28): DOMPilot's own training set (data/train.jsonl, data/val.jsonl =
run 6 recipe: goal / step command / LLM paraphrase, same candidates) + what Laya also reads:
the page's text, address and title, and the full action history, from the raw Mind2Web steps.

    .venv\Scripts\python dompilot\laya_data.py     -> data/laya_train.jsonl, data/laya_val.jsonl

One row per example: {"task_id", "step", "kind", "goal", "history": [action_reprs], "items": [[role, label]],
"target", "op", "url", "title", "text"}. Same task split as DOMPilot (task overlap 0).
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_prep import NUM_TRAIN_FILES, index_html, iter_tasks           # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LINE = re.compile(r'^\[(\d+)\]\s+(\S+)\s+"(.*)"$', re.S)
TEXT_CHARS = 1500


def page_text(html: str) -> str:
    by_id = index_html(html)
    if not by_id:
        return ""
    root = next(iter(by_id.values())).getroottree().getroot()
    return " ".join(" ".join(root.itertext()).split())[:TEXT_CHARS]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    # E51: --dir DIR reads DIR/train.jsonl, DIR/val.jsonl and writes DIR/laya_*.jsonl (default: data/)
    folder = Path(sys.argv[sys.argv.index("--dir") + 1]) if "--dir" in sys.argv else ROOT / "data"
    sets = {}
    for split in ("train", "val"):
        sets[split] = [json.loads(l) for l in open(folder / f"{split}.jsonl", encoding="utf-8")]
    need = {(r["task_id"], r["step"]) for rows in sets.values() for r in rows}
    raw = {}
    for n in range(NUM_TRAIN_FILES):
        for t in iter_tasks(f"data/train/train_{n}.json"):
            for i, act in enumerate(t["actions"]):
                if (t["annotation_id"], i) in need:
                    raw[(t["annotation_id"], i)] = {"text": page_text(act["cleaned_html"]), "website": t["website"],
                                                    "history": t["action_reprs"][:i]}
        print(f"  file {n}: {len(raw)}/{len(need)} steps found", flush=True)
    for split, rows in sets.items():
        out, missing = [], 0
        for r in rows:
            x = raw.get((r["task_id"], r["step"]))
            if x is None:
                missing += 1
                continue
            items = []
            for line in r["elements"]:
                m = LINE.match(line)
                items.append([m.group(2), m.group(3)])
            out.append({"task_id": r["task_id"], "step": r["step"], "kind": r["kind"],
                        "goal": r["instruction"].split("\nPrevious:")[0].strip(), "history": x["history"],
                        "items": items, "target": r["target"], "op": r["op"],
                        "url": f"https://{x['website']}.com/", "title": x["website"], "text": x["text"]})
        with open(folder / f"laya_{split}.jsonl", "w", encoding="utf-8") as f:
            for o in out:
                f.write(json.dumps(o, ensure_ascii=False) + "\n")
        print(f"{split}: {len(out)} rows (missing raw step: {missing})")


if __name__ == "__main__":
    main()
