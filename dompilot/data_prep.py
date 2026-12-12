r"""
Phase 2: Mind2Web -> DOMPilot format.

Every Mind2Web step becomes one training example:

    {
      "instruction": "Find hotel deals in Las Vegas ...\nPrevious: [textbox] Where? -> CLICK",
      "elements":    ['[0] input "Start typing..."', '[1] link "Travelzoo"', ...],
      "target":      0,              # index of the correct element in "elements"
      "op":          "TYPE",         # CLICK | TYPE | SELECT
      "value":       "las vegas",
      "value_span":  [19, 28]        # character start/end of the value inside instruction, or None
    }

Run:
    .venv\Scripts\python dompilot\data_prep.py                      # convert train_10, print 5 examples
    .venv\Scripts\python dompilot\data_prep.py data/train/train_0.json
    .venv\Scripts\python dompilot\data_prep.py --all                # all 11 files -> data/train.jsonl + data/val.jsonl
"""

import hashlib
import json
import random
import re
import sys
from pathlib import Path

from lxml import etree

# Attributes to try, in order, when an element has no visible text.
# (Mind2Web writes aria-label as aria_label.)
FALLBACK_ATTRS = ["aria_label", "placeholder", "title", "alt", "value", "input_value", "name"]

MAX_LABEL = 80        # same cap as extractor.py
# value="..." that means nothing to a reader (checkbox states). Same list in extractor.py.
JUNK_VALUES = {"true", "false", "on", "off", "yes", "no", "0", "1", "-1"}
NUM_NEGATIVES = 40    # wrong elements kept per step (HANDOFF §7: 30-60 fits Colab memory)
# Of those, how many are "hard": look-alikes that MindAct's DeBERTa ranker put in its top 50
# for this step. The rest stay random so the model still sees ordinary pages.
# (Run 2 on the official top-50 protocol: most errors = wrong element among look-alikes;
#  DPR/ANCE/RocketQA: hard negatives beat random ones.)
HARD_NEGATIVES = 20
SEED = 0              # fixed seed -> same sampling every run (reproducible)
MAX_HISTORY = 4       # previous actions kept in the instruction
NUM_TRAIN_FILES = 11  # data/train/train_0.json .. train_10.json
VAL_EVERY = 10        # 1 task in 10 goes to validation (our own held-out set; real test set is locked)

OUT_DIR = Path(__file__).resolve().parent.parent / "data"
RANKS_FILE = OUT_DIR / "m2w_ranks_top50.json"   # made by: official_eval.py --prepare-ranks
_ranks = None


def ranker_ranks(task: dict, step: dict) -> dict:
    """{backend_node_id: rank} for this step's top-50 by MindAct's ranker ({} if file missing)."""
    global _ranks
    if _ranks is None:
        _ranks = json.loads(RANKS_FILE.read_text(encoding="utf-8")) if RANKS_FILE.exists() else {}
    return _ranks.get(f"{task['annotation_id']}_{step['action_uid']}", {})


# ---------------------------------------------------------------- step 1: labels

def clean(text: str) -> str:
    """Squash all runs of whitespace into one space and trim the ends."""
    return re.sub(r"\s+", " ", text or "").strip()


def index_html(cleaned_html: str) -> dict:
    """Parse the HTML once and return {backend_node_id: element}."""
    parser = etree.HTMLParser()                      # forgiving: accepts Mind2Web's <text> tags
    root = etree.fromstring(cleaned_html, parser)
    return {el.get("backend_node_id"): el for el in root.iter() if el.get("backend_node_id")}


def get_label(el) -> str:
    """Visible text of the element, else the first useful attribute."""
    text = clean(" ".join(el.itertext()))            # all text inside, children included
    if text:
        return text[:MAX_LABEL]
    # <label>Return to a different location <input name="sameLocation"></label>
    # (same rule as extractor.py: a wrapping label beats attributes)
    wrap = next((p for p in el.iterancestors() if p.tag == "label"), None)
    if wrap is not None:
        wrapped = clean(" ".join(wrap.itertext()))
        if wrapped:
            return wrapped[:MAX_LABEL]
    for attr in FALLBACK_ATTRS:
        value = clean(el.get(attr))
        if value and not (attr in ("value", "input_value") and value.lower() in JUNK_VALUES):
            return value[:MAX_LABEL]
    return ""


# ---------------------------------------------------------------- step 2: examples

def get_role(tag: str, attrs: dict) -> str:
    """Same mapping as extractor.py's role(), so training text matches live pages."""
    tag = tag.lower()
    if tag == "a":
        return "link"
    if tag in ("button", "select"):
        return tag
    if tag == "textarea":
        return "input"                                   # same job as an input: type text
    if tag == "input":
        t = (attrs.get("type") or "text").lower()
        if t in ("submit", "button", "reset", "image"):
            return "button"
        if t in ("checkbox", "radio"):
            return t
        return "input"
    r = attrs.get("role")
    if r in ("textbox", "combobox"):
        return "input"
    if r == "link":
        return "link"
    return "button"


def describe(candidate: dict, by_id: dict):
    """Candidate -> (role, label), or None if it can't be found or has no label."""
    el = by_id.get(candidate["backend_node_id"])
    if el is None:
        return None
    label = get_label(el)
    if not label:
        return None
    attrs = json.loads(candidate["attributes"])
    return get_role(candidate["tag"], attrs), label


def make_instruction(goal: str, previous: list[str]) -> str:
    """HANDOFF §7 decision: instruction = task goal + previous actions as text.

    Only the last MAX_HISTORY actions are kept: recent steps matter most, and
    long histories make every (instruction, element) pair slower to encode.
    """
    history = "; ".join(clean(p) for p in previous[-MAX_HISTORY:]) or "none"
    return f"{goal}\nPrevious: {history}"


def find_span(value: str, goal: str):
    """Where the value sits in the goal (or step command), ignoring case. [start, end] or None.

    Searched in the goal/command only (it is at the start of the instruction, so
    the positions are the same in both). Previous actions can contain typed values
    too, but pointing there would teach the model to copy old values.
    """
    if not value:
        return None
    start = goal.lower().find(value.lower())
    if start == -1:
        return None
    return [start, start + len(value)]


# Step commands (run 2): Mind2Web only has task goals, but at run time the planner
# sends one command per step ("click Sign in"). We write such commands from the
# step's own description, e.g. "[textbox]  Where? -> TYPE: las vegas".
REPR_RE = re.compile(r"^\[(?P<role>[^\]]*)\]\s*(?P<label>.*?)\s*->\s*(?P<op>[A-Z]+)(?::\s*(?P<value>.*))?$")

TEMPLATES = {   # several phrasings, so the model learns the meaning, not one sentence
    "CLICK": ["click {L}", "click on {L}", "press {L}", "tap {L}", "open {L}", "go to {L}"],
    "TYPE": ["type {V} into {L}", "enter {V} in {L}", "fill {L} with {V}", "write {V} in the {L} field",
             "type {V}", "enter {V} in the {L} box", "type {V} in the {L} field", "put {V} in {L}"],
    "SELECT": ["select {V} from {L}", "choose {V} in {L}", "pick {V} for {L}", "select {V}"],
}
# Extra CLICK phrasings that name the kind of element (run 3, from live-suite failures)
ROLE_CLICK = {
    "button": ["click the {L} button", "press the {L} button"],
    "link": ["click the {L} link", "open the {L} page"],
    "checkbox": ["check {L}", "tick {L}"],
    "radio": ["choose {L}", "pick {L}"],
    "input": ["click the {L} field", "click on the {L} box"],
}
SEARCH_TYPE = ["search for {V}", "search {V}", "look up {V}"]
OWN_LABEL_SHARE = 0.7      # commands use the label the model sees; 30% keep Mind2Web's wording
LONG_VALUE_SHARE = 0.3     # TYPE commands whose value is swapped for a longer phrase
KINDS = ("goal", "step", "para")   # task goal / step command / LLM paraphrase of the step (paraphrases.py)
# run 6 (RESEARCH H25): v1's recipe + paraphrased commands. v1.5's parts (virtual done/none
# candidates, sub-goal kind) were not adopted (E18) and are switched off here.
USE_VIRTUAL = False
PARAPHRASES_FILE = Path(__file__).resolve().parent.parent / "data" / "paraphrases.jsonl"
_paraphrases = None


def paraphrases_of(task_id: str, step_no: int) -> list:
    """LLM-written planner-style commands for this step (paraphrases.py), or []."""
    global _paraphrases
    if _paraphrases is None:
        _paraphrases = {}
        if PARAPHRASES_FILE.exists():
            for line in open(PARAPHRASES_FILE, encoding="utf-8"):
                row = json.loads(line)
                _paraphrases[(row["task_id"], row["step"])] = row["paras"]
    return _paraphrases.get((task_id, step_no), [])
# v1.5 (Phase 9): two virtual candidates in EVERY element list. The model learns to point at them:
#   done -> the instruction (a sub-goal) is already complete on this page   (plan language `do`)
#   none -> nothing on this page matches the instruction                    (`if found`, RESEARCH E16)
VIRTUAL_DONE = ("done", "the goal is already complete")
VIRTUAL_NONE = ("none", "nothing on this page matches")
NONE_SHARE = 0.12          # step/sub-goal examples whose right element is removed -> target none
DONE_SHARE = 0.5           # finished sub-goals turned into "done" examples (train; val keeps all)
SUBGOALS_FILE = Path(__file__).resolve().parent.parent / "data" / "subgoals.jsonl"
_subgoals = None


def subgoals_of(task_id: str):
    """The LLM's split of this task into sub-goals ([{first, last, text}]) or None."""
    global _subgoals
    if _subgoals is None:
        _subgoals = {}
        if SUBGOALS_FILE.exists():
            for line in open(SUBGOALS_FILE, encoding="utf-8"):
                row = json.loads(line)
                _subgoals[row["task_id"]] = row["subgoals"]
    return _subgoals.get(task_id)


def make_step_command(repr_text: str, op: str, value: str, target: tuple, rng: random.Random) -> str:
    """target = (role, label) as shown to the model."""
    role, own_label = target
    m = REPR_RE.match(clean(repr_text))
    repr_label = clean(m.group("label")) if m else ""
    # Run 2 error analysis: Mind2Web's own wording often differs from the label the
    # model sees (checkbox "1" vs "Deluxe Bedroom"), making commands unanswerable.
    label = own_label if (rng.random() < OWN_LABEL_SHARE or not repr_label) else repr_label
    label = label[:50]
    if op in ("TYPE", "SELECT") and not value:
        return f"click {label}"                   # rare: no value recorded
    templates = list(TEMPLATES[op])
    if op == "CLICK":
        templates += ROLE_CLICK.get(role, [])
    if op == "TYPE" and "search" in (own_label + " " + repr_label).lower():
        templates += SEARCH_TYPE
    return rng.choice(templates).format(L=label, V=value)


def random_phrase(goals: list[str], rng: random.Random) -> str:
    """2-6 consecutive words from some task goal: a realistic longer value to type."""
    words = re.sub(r"[^\w\s'&-]", " ", rng.choice(goals)).split()
    n = rng.randint(2, min(6, len(words))) if len(words) >= 2 else len(words)
    start = rng.randint(0, len(words) - n)
    return " ".join(words[start: start + n])


def page_items(task: dict, step_no: int, rng: random.Random):
    """The page at this step as ((target, negatives), "ok") or (None, reason).
    target = (role, label) of the right element; negatives = sampled wrong ones."""
    step = task["actions"][step_no]
    if not step["pos_candidates"]:
        return [], "no_positive"              # target removed by Mind2Web's cleaning

    by_id = index_html(step["cleaned_html"])

    target = describe(step["pos_candidates"][0], by_id)
    if target is None:
        return [], "positive_unlabelled"

    # negatives: labelled, no exact duplicates, and never the target's label again
    # (any role, any case: "WOMEN" vs "Women", link vs button "Search" -> unanswerable)
    negatives = []
    seen = {target}
    target_label = target[1].lower()
    ranks = ranker_ranks(task, step)
    rank_of = {}                                  # best ranker rank per distinct (role, label)
    for c in step["neg_candidates"]:
        d = describe(c, by_id)
        if d is None or d[1].lower() == target_label:
            continue
        r = ranks.get(c["backend_node_id"], 10**9)
        if d not in seen:
            seen.add(d)
            negatives.append(d)
            rank_of[d] = r
        else:
            rank_of[d] = min(rank_of[d], r)
    hard = sorted((d for d in negatives if rank_of[d] < 10**9), key=rank_of.get)[:HARD_NEGATIVES]
    hard_set = set(hard)
    rest = [d for d in negatives if d not in hard_set]
    negatives = hard + rng.sample(rest, min(NUM_NEGATIVES - len(hard), len(rest)))
    return (target, negatives), "ok"


def element_list(items: list, target, rng: random.Random):
    """items + the two virtual candidates, shuffled (so the target is not always [0]) ->
    (element lines, index of target)."""
    if USE_VIRTUAL:
        items = items + [VIRTUAL_DONE, VIRTUAL_NONE]
    rng.shuffle(items)
    width = max(len(role) for role, _ in items)
    return [f'[{i}] {role.ljust(width)} "{label}"' for i, (role, label) in enumerate(items)], items.index(target)


def segment_at(task: dict, step_no: int):
    segs = subgoals_of(task["annotation_id"])
    return next((sg for sg in segs or [] if sg["first"] <= step_no <= sg["last"]), None)


def build_example(task: dict, step_no: int, rng: random.Random, kinds=KINDS, goals=None,
                  none_share=NONE_SHARE if USE_VIRTUAL else 0.0):
    """One Mind2Web step -> (list of example dicts, one per kind), or ([], reason) if unusable.

    goals: task goals seen so far, used to make longer TYPE values for step commands.
    none_share: chance that a step/sub-goal example loses its right element (target = none).
    Val passes kinds incl. "none": the step command again, always without its element.
    """
    page, reason = page_items(task, step_no, rng)
    if not page:
        return [], reason
    target, negatives = page
    step = task["actions"][step_no]
    op = step["operation"]["op"]              # already mapped: HOVER->CLICK, ENTER->CLICK
    value = step["operation"]["value"] if op in ("TYPE", "SELECT") else ""
    history = task["action_reprs"][:step_no]
    seg = segment_at(task, step_no)

    examples = []
    for kind in kinds:
        ex_value, ex_op, gone = value, op, kind == "none"
        if kind == "goal":
            head = clean(task["confirmed_task"])
        elif kind == "subgoal":
            if seg is None:
                continue
            head = clean(seg["text"])
            gone = rng.random() < none_share
        elif kind == "para" and paraphrases_of(task["annotation_id"], step_no):
            # a planner-style command for the same action; its value is copied exactly (checked
            # in paraphrases.py), so the value span is found in it
            head = clean(rng.choice(paraphrases_of(task["annotation_id"], step_no)))
        elif kind == "para" and is_val(task["annotation_id"]):
            continue                              # val: only real paraphrases count as "para"
        else:
            if kind == "para":                    # train: no paraphrase for this step -> a step command
                kind = "step"
            # Live suite: model copied only "goa" of "cheap flights to goa" (Mind2Web values
            # are short). Some TYPE commands get a longer value to teach copying long spans.
            if op == "TYPE" and goals and rng.random() < LONG_VALUE_SHARE:
                ex_value = random_phrase(goals, rng) or value
            head = make_step_command(task["action_reprs"][step_no], op, ex_value, target, rng)
            gone = gone or (kind == "step" and rng.random() < none_share)
        if gone:                                  # the named element is not on this page
            elements, t_index = element_list(negatives, VIRTUAL_NONE, rng)
            ex_op, ex_value = "CLICK", ""
        else:
            elements, t_index = element_list(negatives + [target], target, rng)
        examples.append({
            "task_id": task["annotation_id"],
            "step": step_no,
            "website": task["website"],
            "kind": kind,
            "instruction": make_instruction(head, history),
            "elements": elements,
            "target": t_index,
            "op": ex_op,
            "value": ex_value,
            "value_span": find_span(ex_value, head) if ex_value else None,
            "virtual": "none" if gone else None,
        })
    return examples, "ok"


def build_done_examples(task: dict, rng: random.Random, share: float = DONE_SHARE) -> list:
    """Sub-goal s is finished on the page where the next sub-goal starts -> target = done."""
    segs = subgoals_of(task["annotation_id"]) or []
    out = []
    for seg, nxt in zip(segs, segs[1:]):
        if rng.random() >= share:
            continue
        page, _ = page_items(task, nxt["first"], rng)
        if not page:
            continue
        target, negatives = page              # the next sub-goal's element is just a negative here
        elements, t_index = element_list(negatives + [target], VIRTUAL_DONE, rng)
        out.append({"task_id": task["annotation_id"], "step": nxt["first"], "website": task["website"],
                    "kind": "done",
                    "instruction": make_instruction(clean(seg["text"]), task["action_reprs"][:nxt["first"]]),
                    "elements": elements, "target": t_index, "op": "CLICK", "value": "", "value_span": None,
                    "virtual": "done"})
    return out


def convert_file(tasks: list[dict], kinds_for=lambda task_id: KINDS) -> tuple[list[dict], dict]:
    """All steps of all tasks -> (examples, counts of why steps were kept/skipped).

    kinds_for(task_id) says which instruction kinds to make for that task's steps.
    """
    rng = random.Random(SEED)
    examples, stats, goals = [], {}, []
    for task in tasks:                                    # list or generator (iter_tasks)
        goals.append(clean(task["confirmed_task"]))
        val = is_val(task["annotation_id"])
        for step_no in range(len(task["actions"])):
            exs, reason = build_example(task, step_no, rng, kinds_for(task["annotation_id"]), goals)
            stats[reason] = stats.get(reason, 0) + 1
            examples += exs
        if USE_VIRTUAL:
            examples += build_done_examples(task, rng, 1.0 if val else DONE_SHARE)
    return examples, stats


def show(ex: dict, max_elements: int = 8) -> None:
    """Print one example the way a human would check it."""
    print("-" * 70)
    print(f"{ex['website']}  task {ex['task_id'][:8]}  step {ex['step']}")
    print("INSTRUCTION:", ex["instruction"])
    print(f"ELEMENTS ({len(ex['elements'])}, first {max_elements} + target):")
    shown = set(range(min(max_elements, len(ex["elements"])))) | {ex["target"]}
    for i in sorted(shown):
        mark = "  <== target" if i == ex["target"] else ""
        print("   ", ex["elements"][i] + mark)
    span = ex["value_span"]
    found = repr(ex["instruction"][span[0]:span[1]]) if span else "NOT IN GOAL"
    print(f"ANSWER: target={ex['target']} op={ex['op']} value={ex['value']!r} span={span} -> {found}")


def load_tasks(filename: str) -> list[dict]:
    from huggingface_hub import hf_hub_download

    path = hf_hub_download("osunlp/Mind2Web", filename, repo_type="dataset")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_jsonl(examples: list[dict], out: Path) -> None:
    with open(out, "w", encoding="utf-8") as f:            # one JSON object per line
        for ex in examples:
            f.write(json.dumps(ex, ensure_ascii=False) + "\n")


def is_val(task_id: str) -> bool:
    """Same task always lands in the same split, on any machine (hash of its id)."""
    return int(hashlib.md5(task_id.encode()).hexdigest(), 16) % VAL_EVERY == 0


def print_stats(stats: dict, examples: list[dict]) -> None:
    typed = [e for e in examples if e["op"] in ("TYPE", "SELECT")]
    with_span = sum(1 for e in typed if e["value_span"])
    print("steps:", sum(stats.values()), "|", stats)
    print(f"TYPE/SELECT steps: {len(typed)} | value found in goal: {with_span}")


def iter_tasks(filename: str):
    """Yield tasks one at a time instead of loading a ~600 MB file whole (laptop RAM)."""
    import ijson
    from huggingface_hub import hf_hub_download

    path = hf_hub_download("osunlp/Mind2Web", filename, repo_type="dataset")
    with open(path, "rb") as f:
        yield from ijson.items(f, "item", use_float=True)


def code_version() -> str:
    """Short hash of this file: saved parts from older code are never reused."""
    return hashlib.md5(Path(__file__).read_bytes()).hexdigest()[:8]


def convert_all(all_kinds: bool = False, out_dir: Path = OUT_DIR) -> None:
    """All 11 train files -> data/train.jsonl + data/val.jsonl (split by task).

    Each file's result is saved to data/parts/<code version>/ as soon as it is done,
    so a stopped run continues where it stopped, and only one task is in memory.
    """
    # E51 (v5 Laya data): all_kinds = every train step as goal AND step command AND paraphrase (3x data),
    # written to its own folder so the run-6 / v4 files stay as they are
    parts = OUT_DIR / "parts" / (code_version() + ("-allkinds" if all_kinds else ""))
    parts.mkdir(parents=True, exist_ok=True)
    for n in range(NUM_TRAIN_FILES):
        filename = f"data/train/train_{n}.json"
        done = parts / f"{n}.stats.json"
        if done.exists():
            print(f"[{n + 1}/{NUM_TRAIN_FILES}] {filename} already done", flush=True)
            continue
        print(f"[{n + 1}/{NUM_TRAIN_FILES}] {filename} ...", flush=True)
        mix = random.Random(SEED + 1 + n)                  # per file -> resumable, still reproducible
        # train: each step once, as goal / step command / paraphrase (1/3 each)
        # val:   each step in every kind -> each kind scored separately
        def kinds_for(task_id):
            # train: one kind per step (goal / step / para, 1/3 each); val: every kind. A step
            # without a paraphrase falls back to a step command (build_example's else branch).
            return KINDS if is_val(task_id) or all_kinds else (mix.choice(KINDS),)
        examples, stats = convert_file(iter_tasks(filename), kinds_for)
        save_jsonl([e for e in examples if not is_val(e["task_id"])], parts / f"{n}.train.jsonl")
        save_jsonl([e for e in examples if is_val(e["task_id"])], parts / f"{n}.val.jsonl")
        done.write_text(json.dumps(stats))                 # written last = "this file is complete"
        del examples

    stats, train, val = {}, [], []
    for n in range(NUM_TRAIN_FILES):
        for k, v in json.loads((parts / f"{n}.stats.json").read_text()).items():
            stats[k] = stats.get(k, 0) + v
        for split, rows in (("train", train), ("val", val)):
            with open(parts / f"{n}.{split}.jsonl", encoding="utf-8") as f:
                rows += [json.loads(line) for line in f]
    out_dir.mkdir(parents=True, exist_ok=True)
    save_jsonl(train, out_dir / "train.jsonl")
    save_jsonl(val, out_dir / "val.jsonl")
    print("=" * 70)
    print_stats(stats, train + val)
    print(f"train: {len(train)} examples, {len({e['task_id'] for e in train})} tasks")
    print(f"val:   {len(val)} examples, {len({e['task_id'] for e in val})} tasks")
    print("saved:", out_dir / "train.jsonl", "and", out_dir / "val.jsonl")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")         # Windows console defaults to cp1252
    arg = sys.argv[1] if len(sys.argv) > 1 else "data/train/train_10.json"
    if arg == "--all":
        # --all [--all-kinds] [--out DIR]
        out = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else OUT_DIR
        convert_all("--all-kinds" in sys.argv, out)
        return

    tasks = load_tasks(arg)
    examples, stats = convert_file(tasks)
    OUT_DIR.mkdir(exist_ok=True)
    out = OUT_DIR / (Path(arg).stem + ".jsonl")
    save_jsonl(examples, out)

    for ex in random.Random(1).sample(examples, min(5, len(examples))):
        show(ex)
    print("=" * 70)
    print("tasks:", len(tasks))
    print_stats(stats, examples)
    print("saved:", out)


if __name__ == "__main__":
    main()
