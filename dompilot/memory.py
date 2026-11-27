r"""
Site memory (RESEARCH E33): what DOMPilot has learned about each website, so it gets better with use.

One JSON file per site (host) in DOMPILOT_MEMORY_DIR (default data/memory/):
  programs   effective programs of verified runs (patches applied), generalised to TEMPLATES: values of the goal
             that appear in the program become slots, so "add the Red Lamp to the cart" also serves
             "add the Blue Mug to the cart" - a repeat or a variant needs 0 planner calls.
  pages      page kinds seen (path pattern -> the labels on them): told to the planner on a first visit to a
             new goal, so it names elements right the first time.
  decisions  command -> the element that worked (role, label, which copy), from verified runs only: the
             executor can use it without running the model.
Every item counts wins and fails; an item that fails more than it wins is not used any more.

The memory never decides alone what is true: a recalled program still runs line by line through DOMPilot, and
anything it cannot do is patched by the planner and learned again.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10, "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
NUM_RE = r"(?:\d+|" + "|".join(sorted(NUM_WORDS, key=len, reverse=True)) + r")"
MAX_PROGRAMS, MAX_PAGES, MAX_LABELS, MAX_DECISIONS = 200, 60, 60, 2000
SECRET = re.compile(r"pass(word|code)?|\bpin\b|secret|token|otp|cvv|card", re.I)
STOP = {"the", "a", "an", "to", "of", "and", "in", "on", "for", "with", "my", "me", "it", "then", "into", "from", "at"}


def memory_dir() -> Path:
    return Path(os.environ.get("DOMPILOT_MEMORY_DIR", ROOT / "data" / "memory"))


def host_of(url: str) -> str:
    h = (urlparse(url).netloc or url).lower()
    return h[4:] if h.startswith("www.") else h


def path_pattern(url: str) -> str:
    """/watch/solo-leveling/ep-3 -> /watch/*/*; /product/123 -> /product/#: one key per kind of page."""
    parts = [p for p in urlparse(url).path.split("/") if p]
    out = []
    for p in parts[:4]:
        if re.fullmatch(r"\d+", p):
            out.append("#")
        elif len(out) >= 1 and (re.search(r"\d", p) or "-" in p or len(p) > 24):
            out.append("*")
        else:
            out.append(p.lower())
    return "/" + "/".join(out)


def norm_goal(goal: str) -> str:
    g = " ".join(goal.lower().split())
    return g.rstrip(" .!?")


def words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP}


def _num(s: str) -> int | None:
    s = s.lower()
    return int(s) if s.isdigit() else NUM_WORDS.get(s)


QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')
REPEAT = re.compile(r"^(\s*repeat\s+)(\d+)(\s*:)", re.M)
# where a program carries the USER's data (a slot) rather than the site's own words
DATA_POS = [re.compile(r'^\s*(?:type|select)\s+"((?:[^"\\]|\\.)*)"', re.M),          # the value typed / chosen
            re.compile(r'^\s*search\s+"((?:[^"\\]|\\.)*)"', re.M),
            re.compile(r'^\s*(?:click|open)(?:\s+next)?\s+"((?:[^"\\]|\\.)*)"', re.M),    # a target ...
            re.compile(r'\bnear\s+"((?:[^"\\]|\\.)*)"')]                                  # ... or an anchor
UI_WORDS = {"log", "login", "logout", "sign", "signin", "signup", "up", "in", "out", "submit", "search", "next", "previous",
            "prev", "back", "add", "to", "cart", "checkout", "check", "ok", "continue", "save", "cancel", "close", "buy",
            "now", "menu", "home", "settings", "more", "open", "play", "pause", "send", "post", "delete", "remove",
            "edit", "view", "details", "show", "all", "go", "the", "my", "account", "profile", "register", "apply",
            "filter", "sort", "confirm", "yes", "no", "done", "finish", "start", "new", "create", "update", "subscribe"}


def _slot_values(program: str, g: str) -> list[str]:
    vals = set()
    for rx in DATA_POS:
        for v in rx.findall(program):
            ws = re.findall(r"[a-z0-9]+", v.lower())
            if len(v) < 2 or not ws or all(w in UI_WORDS for w in ws):
                continue
            if re.search(r"(?<![a-z0-9])" + re.escape(v.lower()) + r"(?![a-z0-9])", g):
                vals.add(v)
    return sorted(vals, key=len, reverse=True)                        # longest first: "Red Lamp" before "Lamp"


def make_template(goal: str, program: str) -> tuple[str, str, list[str]]:
    """Generalise (goal, program) into (goal template, program template, slot kinds).
    A slot is a value in a data position of the program (typed text, searched text, a target or anchor that is not
    just UI words) found as whole words in the goal, or a number of the goal used as a `repeat N` count.
    The goal template is a regex over the normalised goal; the program template has {0}, {1} ..."""
    g = norm_goal(goal)
    prog = program
    values = _slot_values(program, g)
    slots: list[tuple[int, int, str]] = []                  # (start, end, kind) in g
    taken = [False] * len(g)
    kinds: list[str] = []
    for v in values:
        i = g.find(v.lower())
        while i >= 0 and any(taken[i:i + len(v)]):
            i = g.find(v.lower(), i + 1)
        if i < 0:
            continue
        # whole words only: "Lamp" inside "Lamps" is not a slot
        if (i > 0 and g[i - 1].isalnum()) or (i + len(v) < len(g) and g[i + len(v)].isalnum()):
            continue
        for k in range(i, i + len(v)):
            taken[k] = True
        slots.append((i, i + len(v), "text:" + v))
    counts = {int(m[1]) for m in REPEAT.findall(program)}       # numbers used as `repeat N` counts
    for m in re.finditer(r"\b" + NUM_RE + r"\b", g):
        if any(taken[m.start():m.end()]) or _num(m.group()) not in counts:
            continue
        for k in range(m.start(), m.end()):
            taken[k] = True
        slots.append((m.start(), m.end(), "num:" + str(_num(m.group()))))
    slots.sort()
    # the goal template (regex) and the program template ({0}, {1} ...)
    parts, last = [], 0
    for n, (a, b, kind) in enumerate(slots):
        parts.append(re.escape(g[last:a]))
        parts.append(f"(?P<s{n}>{NUM_RE})" if kind.startswith("num:") else f"(?P<s{n}>.+?)")
        last = b
        kinds.append(kind)
    parts.append(re.escape(g[last:]))
    goal_re = "^" + "".join(parts) + "$"
    # text slots: every whole-word occurrence inside quoted strings, longest value first, via sentinels so a
    # replaced value is never matched again ("demo" must not touch "demo123")
    order = sorted((n for n, k in enumerate(kinds) if k.startswith("text:")), key=lambda n: -len(kinds[n]))

    def fill_quoted(m):
        s = m.group(1)
        for n in order:
            v = kinds[n][5:]
            s = re.sub(r"(?<![A-Za-z0-9])" + re.escape(v) + r"(?![A-Za-z0-9])", f"\x00{n}\x00", s, flags=re.I)
        return '"' + s + '"'

    prog = QUOTED.sub(fill_quoted, prog)
    for n, kind in enumerate(kinds):
        if kind.startswith("num:"):
            prog = REPEAT.sub(lambda m: m.group(1) + ("{" + str(n) + "}" if m.group(2) == kind[4:] else m.group(2))
                              + m.group(3), prog)
    prog = re.sub("\x00(\\d+)\x00", r"{\1}", prog)
    return goal_re, prog, kinds


def fill_template(goal: str, goal_re: str, prog_t: str, kinds: list[str]) -> str | None:
    m = re.match(goal_re, norm_goal(goal))
    if m is None:
        return None
    out = prog_t
    for n, kind in enumerate(kinds):
        val = m.group(f"s{n}")
        if kind.startswith("num:"):
            num = _num(val)
            if num is None:
                return None
            val = str(num)
        else:
            # keep the user's spelling of the value, from the original goal
            i = goal.lower().find(val)
            val = goal[i:i + len(val)] if i >= 0 else val
        out = out.replace("{" + str(n) + "}", val)
    return out


class SiteMemory:
    def __init__(self, url_or_host: str, folder: Path | None = None):
        self.host = host_of(url_or_host) if ("/" in url_or_host or ":" in url_or_host) else url_or_host.lower()
        self.folder = Path(folder) if folder else memory_dir()
        self.file = self.folder / (re.sub(r"[^\w.-]", "_", self.host) + ".json")
        data = {}
        if self.file.exists():
            try:
                data = json.loads(self.file.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        self.programs: list[dict] = data.get("programs", [])
        self.pages: dict[str, dict] = data.get("pages", {})
        self.decisions: dict[str, dict] = data.get("decisions", {})
        self.skills: dict[str, str] = data.get("skills", {})     # plan_lang `do` expansions ("host|sub-goal")

    # ------------------------------------------------------------------ programs
    @staticmethod
    def _trusted(item: dict) -> bool:
        return item.get("wins", 0) > item.get("fails", 0)

    def recall(self, goal: str) -> tuple[str, dict] | None:
        """A program for this goal: the same goal done before, or a template it fits. (program, item)"""
        g = norm_goal(goal)
        best = None
        for item in self.programs:
            if not self._trusted(item):
                continue
            if item["goal_norm"] == g:
                prog, rank = item["program"], 2
            else:
                prog = fill_template(goal, item["goal_re"], item["program_t"], item["kinds"]) if item["kinds"] else None
                rank = 1
            if prog is None:
                continue
            score = (rank, item.get("wins", 0) - item.get("fails", 0), item.get("last", 0))
            if best is None or score > best[0]:
                best = (score, prog, item)
        return (best[1], best[2]) if best else None

    def learn_program(self, goal: str, program: str, ok: bool, recalled: dict | None = None) -> None:
        """After a run: ok = verified (or done when nothing can verify)."""
        if recalled is not None:
            recalled["wins" if ok else "fails"] = recalled.get("wins" if ok else "fails", 0) + 1
            recalled["last"] = time.time()
        if not ok or not program.strip():
            return
        g = norm_goal(goal)
        goal_re, prog_t, kinds = make_template(goal, program)
        for item in self.programs:
            if item["goal_norm"] == g and item["program"] == program:
                if item is not recalled:
                    item["wins"] = item.get("wins", 0) + 1
                    item["last"] = time.time()
                return
        self.programs.append({"goal": goal, "goal_norm": g, "program": program, "goal_re": goal_re,
                              "program_t": prog_t, "kinds": kinds, "wins": 1, "fails": 0, "last": time.time()})
        self.programs = sorted(self.programs, key=lambda i: (self._trusted(i), i.get("last", 0)))[-MAX_PROGRAMS:]

    def examples(self, goal: str, k: int = 3) -> list[tuple[str, str]]:
        """Programs of the most similar trusted goals (few-shot examples for the planner)."""
        q = words(goal)
        scored = []
        for item in self.programs:
            if not self._trusted(item):
                continue
            w = words(item["goal"])
            sim = len(q & w) / max(1, len(q | w))
            scored.append((sim, item.get("last", 0), item["goal"], item["program"]))
        scored.sort(reverse=True)
        return [(g, p) for sim, _, g, p in scored[:k] if sim > 0]

    # ------------------------------------------------------------------ pages
    def observe_page(self, url: str, labels: list[str]) -> None:
        key = path_pattern(url)
        page = self.pages.setdefault(key, {"seen": 0, "labels": {}, "example": url})
        page["seen"] += 1
        page["last"] = time.time()
        for lab in labels:
            lab = " ".join(lab.split())[:60]
            if lab:
                page["labels"][lab] = page["labels"].get(lab, 0) + 1
        if len(page["labels"]) > MAX_LABELS * 2:              # keep the frequent ones
            page["labels"] = dict(sorted(page["labels"].items(), key=lambda kv: -kv[1])[:MAX_LABELS])
        if len(self.pages) > MAX_PAGES:
            for k in sorted(self.pages, key=lambda k: self.pages[k].get("last", 0))[:len(self.pages) - MAX_PAGES]:
                del self.pages[k]

    def site_map(self, max_pages: int = 8, max_labels: int = 25) -> str:
        if not self.pages:
            return ""
        lines = []
        for key, page in sorted(self.pages.items(), key=lambda kv: -kv[1]["seen"])[:max_pages]:
            labs = [lab for lab, _ in sorted(page["labels"].items(), key=lambda kv: -kv[1])[:max_labels]]
            lines.append(f"  {key} (seen {page['seen']}x): " + ", ".join(f'"{lab}"' for lab in labs))
        return "\n".join(lines)

    # ------------------------------------------------------------------ decisions
    @staticmethod
    def _dkey(url: str, command: str) -> str:
        return path_pattern(url) + "|" + " ".join(command.lower().split())

    def decision(self, url: str, command: str) -> dict | None:
        d = self.decisions.get(self._dkey(url, command))
        return d if d and self._trusted(d) else None

    def learn_decision(self, url: str, command: str, role: str, label: str, nth: int, ok: bool) -> None:
        key = self._dkey(url, command)
        d = self.decisions.get(key)
        if d is None or (d["role"], d["label"], d["nth"]) != (role, label, nth):
            if not ok:
                if d is not None and (d["role"], d["label"]) == (role, label):
                    d["fails"] = d.get("fails", 0) + 1
                return
            d = self.decisions[key] = {"role": role, "label": label, "nth": nth, "wins": 0, "fails": 0}
        d["wins" if ok else "fails"] += 1
        d["last"] = time.time()
        if len(self.decisions) > MAX_DECISIONS:
            for k in sorted(self.decisions, key=lambda k: self.decisions[k].get("last", 0))[:len(self.decisions) - MAX_DECISIONS]:
                del self.decisions[k]

    # ------------------------------------------------------------------ storage
    def save(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"host": self.host, "programs": self.programs, "pages": self.pages,
                                   "decisions": self.decisions, "skills": self.skills}, indent=1,
                                  ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.file)

    def context(self, goal: str) -> str:
        """What the planner is told about this site on a first write: pages seen + similar verified programs."""
        parts = []
        sm = self.site_map()
        if sm:
            parts.append("Pages of this site seen before (path: element labels):\n" + sm)
        ex = self.examples(goal, k=3)
        if ex:
            shown = ["Goal: " + g + "\n" + "\n".join("  " + line for line in prog.splitlines()) for g, prog in ex]
            parts.append("Programs that worked on this site before:\n" + "\n\n".join(shown))
        return "\n\n".join(parts)

    def log_training(self, goal: str, examples: list[dict]) -> None:
        """Append a verified run's decisions to the executor's training set (RESEARCH E35): what Laya can be
        fine-tuned on later. Examples where the LLM picked the element (Laya was unsure) are the most useful.
        Typed values in password-like fields are masked."""
        if not examples:
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        with open(self.folder / "_training.jsonl", "a", encoding="utf-8") as f:
            for ex in examples:
                ex = dict(ex, host=self.host, goal=goal, time=time.time())
                if ex.get("target", -1) >= 0 and SECRET.search(ex["elements"][ex["target"]][1] or ""):
                    ex["command"] = re.sub(r"^(type\s+).*?(\s+into\s+)", r"\1***\2", ex["command"], flags=re.I)
                # history lines "[input] Password -> TYPE: hunter2" carry typed values too
                ex["history"] = [re.sub(r"(-> TYPE: ).*", r"\1***", h) if SECRET.search(h.split(" -> ")[0]) else h
                                 for h in ex.get("history", [])]
                f.write(json.dumps(ex, ensure_ascii=False) + "\n")

    def stats(self) -> dict:
        return {"programs": len(self.programs), "trusted": sum(map(self._trusted, self.programs)),
                "pages": len(self.pages), "decisions": len(self.decisions), "skills": len(self.skills)}
