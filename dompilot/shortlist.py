r"""
Phase 5: cheap first pass for big pages.

Scoring every element with the model costs ~20 ms per element on a laptop CPU, so a
3,000-element page takes about a minute. A shortlist keeps the K elements whose words
overlap most with the instruction (rare words count more), and only those go to the model.

    from shortlist import shortlist
    keep = shortlist("click the Sign in button", lines, k=50)   # indices into lines

Study mode (measures how often the right element survives, on our val tasks, CPU only):
    .venv\Scripts\python dompilot\shortlist.py --study
"""

import argparse
import math
import re
import sys
from collections import Counter
from pathlib import Path

STOP = {"the", "a", "an", "to", "of", "in", "on", "for", "and", "or", "with", "into", "from",
        "at", "by", "is", "it", "this", "that", "my", "me", "i", "you", "your", "as", "be"}
# words in a command that hint at the element's role (same roles as extractor.py)
ROLE_HINTS = {"button": "button", "link": "link", "page": "link", "field": "input", "box": "input",
              "type": "input", "enter": "input", "fill": "input", "search": "input",
              "select": "select", "dropdown": "select", "check": "checkbox", "tick": "checkbox"}
LINE_RE = re.compile(r'^\[\d+\]\s+(\S+)\s+"(.*)"$')


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP]


def has_overlap(instruction: str, lines: list[str]) -> bool:
    """Does any element share a word with the command? (no -> shortlist would be guessing)"""
    q = set(words(instruction.split("\nPrevious:")[0]))
    return any(q & set(words(m.group(2))) for m in map(LINE_RE.match, lines) if m)


def shortlist(instruction: str, lines: list[str], k: int = 50) -> list[int]:
    """Indices of the k elements most likely meant by the instruction (page order kept)."""
    if len(lines) <= k:
        return list(range(len(lines)))
    head = instruction.split("\nPrevious:")[0]          # history would match old elements
    q = set(words(head))
    hinted = {ROLE_HINTS[w] for w in q if w in ROLE_HINTS}
    parsed = [LINE_RE.match(l) for l in lines]
    elem_words = [set(words(m.group(2))) if m else set() for m in parsed]
    df = Counter(w for ws in elem_words for w in ws)
    n = len(lines)
    scores = []
    for i, ws in enumerate(elem_words):
        s = sum(math.log((n + 1) / (df[w] + 1)) + 1 for w in q & ws)
        if parsed[i] and parsed[i].group(1) in hinted:
            s += 0.5                                     # small nudge, never beats a word match
        scores.append(s)
    best = sorted(range(n), key=lambda i: (-scores[i], i))[:k]
    return sorted(best)


def study(ks=(10, 20, 50, 100)) -> None:
    """Recall@k of the shortlist on whole val pages, for goals and step commands."""
    import hashlib
    import random
    import statistics
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from data_prep import clean, describe, index_html, make_instruction, make_step_command
    from official_eval import iter_split

    found = {"goal": Counter(), "step": Counter()}
    steps, sizes = 0, []
    for task in iter_split("val"):
        for step_no, st in enumerate(task["actions"]):
            if not st["pos_candidates"]:
                continue
            by_id = index_html(st["cleaned_html"])
            doc_pos = {b: i for i, b in enumerate(by_id)}
            cands = sorted(st["pos_candidates"] + st["neg_candidates"],
                           key=lambda c: doc_pos.get(c["backend_node_id"], 10**9))
            pos_ids = {c["backend_node_id"] for c in st["pos_candidates"]}
            items, is_pos = [], []
            for c in cands:
                d = describe(c, by_id)
                if d:
                    items.append(d)
                    is_pos.append(c["backend_node_id"] in pos_ids)
            if not any(is_pos):
                continue
            width = max(len(r) for r, _ in items)
            lines = [f'[{i}] {r.ljust(width)} "{l}"' for i, (r, l) in enumerate(items)]
            sid = f"{task['annotation_id']}_{st['action_uid']}"
            rng = random.Random(int(hashlib.md5(sid.encode()).hexdigest()[:8], 16))
            target = items[is_pos.index(True)]
            heads = {"goal": clean(task["confirmed_task"]),
                     "step": make_step_command(task["action_reprs"][step_no], st["operation"]["op"],
                                               st["operation"]["value"], target, rng)}
            for kind, head in heads.items():
                instr = make_instruction(head, task["action_reprs"][:step_no])
                for k in ks:
                    found[kind][k] += any(is_pos[i] for i in shortlist(instr, lines, k))
            steps += 1
            sizes.append(len(lines))
    print(f"val whole pages: {steps} steps (with a labelled right element), "
          f"elements per page median {statistics.median(sizes):.0f}, max {max(sizes)}")
    for kind in ("goal", "step"):
        print(f"  {kind:5} recall@" + "  @".join(f"{k} {found[kind][k] / steps:.3f}" for k in ks))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--study", action="store_true")
    if ap.parse_args().study:
        study()
