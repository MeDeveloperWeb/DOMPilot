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

Hardening (RESEARCH E36):
  - no secrets on disk: a value typed into a password-like field is kept only as a template slot (the goal is
    stored masked, the exact repeat is recalled through the template); if it is not a slot the program is not
    stored. Decision keys hold no typed values; secrets seen in a run are scrubbed from pages / decisions / skills.
  - bounded slots: a slot holds at most the original's words + 2 and no extra "and" / "," / ";"; a template
    needs >= 2 fixed words, so "add the red lamp and the blue mug" does not fit the one-item template.
  - trust: items learned from an unchecked "done" are candidates; they are recalled only after 2 wins with no
    fail, or when no verified item fits. A remembered commit/create-like click needs 2 wins.
  - save() merges with the file on disk under a lock file: the extension server and the MCP server can both write.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse

ROOT = Path(__file__).resolve().parent.parent
NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10, "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
NUM_RE = r"(?:\d+|" + "|".join(sorted(NUM_WORDS, key=len, reverse=True)) + r")"
MAX_PROGRAMS, MAX_PAGES, MAX_LABELS, MAX_DECISIONS = 200, 60, 60, 2000
SECRET = re.compile(r"pass(word|code)?|\bpin\b|secret|token|otp|cvv|card", re.I)
STOP = {"the", "a", "an", "to", "of", "and", "in", "on", "for", "with", "my", "me", "it", "then", "into", "from", "at"}
SLOT_EXTRA_WORDS = 2       # E36: a slot may hold the original value's word count + 2 words
SLOT_JOINS = (" and ", ",", ";")   # ... and none of these unless the original had it (one item, not two)
MIN_FIXED_WORDS = 2        # E36: a goal template needs this much non-slot text, or it fits nearly any goal
# E36: clicks that commit or create something; a remembered one skips the model only after 2 wins
# ("Checkout" is left out on purpose: it only opens a page, and plan_lang.RISKY asks permission for it anyway)
RISKY_LABEL = re.compile(r"\b(submit|pay|delete|send|create|add|buy|purchase|order|remove|post|publish|transfer|"
                         r"donate|confirm|save|book|register|sign\s?up|subscribe|unsubscribe|update|new)\b", re.I)
LOCK_STALE_S, LOCK_WAIT_S = 10.0, 15.0     # a save takes milliseconds: an older lock file is from a dead process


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
TYPED = re.compile(r'^\s*type\s+"((?:[^"\\]|\\.)*)"\s+into\s+"((?:[^"\\]|\\.)*)"', re.M)


def _unq(s: str) -> str:
    return s.replace('\\"', '"').replace("\\\\", "\\")


def secret_values(program: str) -> set[str]:
    """Values a program types into password-like fields, as written in the program (quotes escaped).
    A {n} placeholder is a slot, not a value."""
    return {v for v, field in TYPED.findall(program)
            if v and not re.fullmatch(r"\{\d+\}", v) and SECRET.search(_unq(field))}


def _command_secrets(command: str, label: str = "") -> set[str]:
    """The value of plan_lang's unquoted "type V into F" when F (or the element typed into) is password-like.
    Every " into " is tried as the split: the field's name may contain "into" too ("Log into account")."""
    m = re.match(r"^\s*type\s+(.+?)\s*$", command or "", re.I | re.S)
    out = set()
    for cut in re.finditer(r"\s+into\s+", m.group(1) if m else "", re.I):
        v, field = m.group(1)[:cut.start()].strip(), m.group(1)[cut.end():]
        if SECRET.search(field) or SECRET.search(label or ""):
            v = v[1:-1] if len(v) > 1 and v[0] == v[-1] == '"' else v
            if v:
                out.add(v)
    return out


def _forms(secret: str) -> set[str]:
    """Every way a secret can appear in our JSON: raw, program-escaped, regex-escaped, whitespace-normalised."""
    out = set()
    for s in {secret, _unq(secret), " ".join(secret.split())}:
        for f in (s, re.escape(s), s.replace("\\", "\\\\").replace('"', '\\"')):
            if f:
                out.add(json.dumps(f, ensure_ascii=False)[1:-1].lower())
    return out


def _leaks(obj, secrets) -> bool:
    blob = json.dumps(obj, ensure_ascii=False).lower()
    return any(f in blob for s in secrets if s for f in _forms(s))


def _mask(text: str, secrets) -> str:
    for s in sorted((s for s in secrets if s), key=len, reverse=True):
        for f in {s, _unq(s)}:
            text = re.sub(re.escape(f), "***", text, flags=re.I)
    return text


def _scrub(obj, secrets):
    """A copy of a JSON-like value with every secret masked inside its strings (dict keys are left alone)."""
    if isinstance(obj, str):
        return _mask(obj, secrets)
    if isinstance(obj, list):
        return [_scrub(x, secrets) for x in obj]
    if isinstance(obj, dict):
        return {k: _scrub(v, secrets) for k, v in obj.items()}
    return obj


def _mask_url(url: str) -> str:
    """Query parameters with password-like names (a GET login form) are masked."""
    u = urlparse(url)
    if not u.query:
        return url
    q = parse_qsl(u.query, keep_blank_values=True)
    if not any(SECRET.search(k) for k, _ in q):
        return url
    q = [(k, "***" if SECRET.search(k) else v) for k, v in q]
    return u._replace(query=urlencode(q, safe="*")).geturl()


def _shape(value: str) -> str:
    """What a secret slot keeps of its value: the word count and any "and" / "," / ";" (for the slot guard)."""
    return " ".join("and" if w.lower() == "and" else re.sub(r"[^,;]+", "*", w) for w in value.split()) or "*"


def _slot_fits(val: str, orig: str) -> bool:
    """E36: one value, not a list - no more than the original's words + 2, no new "and" / "," / ";"."""
    if len(val.split()) > len(orig.split()) + SLOT_EXTRA_WORDS:
        return False
    v, o = f" {val.lower()} ", f" {orig.lower()} "
    return all(j not in v or j in o for j in SLOT_JOINS)


def _fixed_words(goal_re: str, n_slots: int) -> int:
    """Words of a goal template outside its slots."""
    s = goal_re
    for n in range(n_slots):
        s = s.replace(f"(?P<s{n}>{NUM_RE})", " ").replace(f"(?P<s{n}>.+?)", " ")
    return len(re.findall(r"[a-z0-9]+", re.sub(r"\\(.)", r"\1", s)))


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


def make_template(goal: str, program: str, secrets=()) -> tuple[str, str, list[str]]:
    """Generalise (goal, program) into (goal template, program template, slot kinds).
    A slot is a value in a data position of the program (typed text, searched text, a target or anchor that is not
    just UI words) found as whole words in the goal, or a number of the goal used as a `repeat N` count.
    The goal template is a regex over the normalised goal; the program template has {0}, {1} ...
    A value typed into a password-like field (or one of `secrets`, values known to be secret) gets the kind
    "secret:<shape>" - the value itself is not kept (E36)."""
    g = norm_goal(goal)
    prog = program
    values = _slot_values(program, g)
    secret = {_unq(s).lower() for s in secret_values(program)} | {s.lower() for s in secrets if s}
    slots: list[tuple[int, int, str, str]] = []             # (start, end, kind, value) in g
    taken = [False] * len(g)
    kinds: list[str] = []
    vals: list[str] = []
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
        slots.append((i, i + len(v), "secret:" + _shape(v) if _unq(v).lower() in secret else "text:" + v, v))
    counts = {int(m[1]) for m in REPEAT.findall(program)}       # numbers used as `repeat N` counts
    for m in re.finditer(r"\b" + NUM_RE + r"\b", g):
        if any(taken[m.start():m.end()]) or _num(m.group()) not in counts:
            continue
        for k in range(m.start(), m.end()):
            taken[k] = True
        slots.append((m.start(), m.end(), "num:" + str(_num(m.group())), m.group()))
    slots.sort()
    # E36: too little fixed text ("{0}", "buy {0}") would fit almost any goal - no template then
    fixed = "".join(" " if taken[k] else g[k] for k in range(len(g)))
    if len(re.findall(r"[a-z0-9]+", fixed)) < MIN_FIXED_WORDS:
        slots = []
    # the goal template (regex) and the program template ({0}, {1} ...)
    parts, last = [], 0
    for n, (a, b, kind, v) in enumerate(slots):
        parts.append(re.escape(g[last:a]))
        parts.append(f"(?P<s{n}>{NUM_RE})" if kind.startswith("num:") else f"(?P<s{n}>.+?)")
        last = b
        kinds.append(kind)
        vals.append(v)
    parts.append(re.escape(g[last:]))
    goal_re = "^" + "".join(parts) + "$"
    # text slots: every whole-word occurrence inside quoted strings, longest value first, via sentinels so a
    # replaced value is never matched again ("demo" must not touch "demo123")
    order = sorted((n for n, k in enumerate(kinds) if not k.startswith("num:")), key=lambda n: -len(vals[n]))

    def fill_quoted(m):
        s = m.group(1)
        for n in order:
            v = vals[n]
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
    # E36: also checked here, so templates saved before the guard existed cannot fit everything
    if kinds and _fixed_words(goal_re, len(kinds)) < MIN_FIXED_WORDS:
        return None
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
            if not _slot_fits(val, kind.split(":", 1)[1]):          # E36: one value, not "X and Y"
                return None
            # keep the user's spelling of the value, from the original goal
            i = goal.lower().find(val)
            val = goal[i:i + len(val)] if i >= 0 else val
        out = out.replace("{" + str(n) + "}", val)
    return out


def _ckey(command: str) -> str:
    """A command without the value it types or selects: "type demo123 into Password" -> "type|password".
    E36: no secrets in keys, and every value typed into one field shares one decision."""
    c = " ".join(command.lower().split())
    m = re.match(r"^(type)\s+(?:.*\s+)?into\s+(.+)$", c) or re.match(r"^(select)\s+(?:.*\s+)?from\s+(.+)$", c)
    if m:
        kind, target = m.group(1), m.group(2)
    else:
        kind, _, target = c.partition(" ")
        if kind in ("type", "select"):                    # a value with no field named: keep no part of it
            target = ""
    return kind + "|" + " ".join(target.replace('"', " ").split())


def _migrate_dkey(key: str) -> str:
    """A decision key from before E36 ("<path>|<whole command>") in the new form ("<path>|<kind>|<target>")."""
    pattern, sep, rest = key.partition("|")
    return key if not sep or re.match(r"^[a-z_]+\|", rest) else pattern + "|" + _ckey(rest)


def _pkey(item: dict) -> tuple:
    """One program item per (goal, program); template-only items (secrets) have no literal program."""
    return item.get("goal_norm", ""), item.get("program") or "\x00" + item.get("program_t", "")


def _shown_program(item: dict) -> str:
    """The program as the planner may see it: template-only items with their values, secrets as ***."""
    if item.get("program"):
        return item["program"]
    out = item.get("program_t", "")
    for n, k in enumerate(item.get("kinds", [])):
        kind, _, v = k.partition(":")
        out = out.replace("{" + str(n) + "}", "***" if kind == "secret" else v)
    return out


def _merge_counts(into: dict, other: dict) -> dict:
    """Two copies of one item (this process's and the file's): keep the larger counters (E36)."""
    for c in ("wins", "fails", "last"):
        into[c] = max(into.get(c, 0), other.get(c, 0))
    if "verified" in into or "verified" in other:
        into["verified"] = bool(into.get("verified") or other.get("verified"))
    return into


def _merge_decision(a: dict, b: dict) -> dict:
    if (a.get("role"), a.get("label"), a.get("nth")) == (b.get("role"), b.get("label"), b.get("nth")):
        return _merge_counts(a, b)
    return a if a.get("last", 0) >= b.get("last", 0) else b      # another element won since: the newer one


def _leaker(secrets):
    """A test 'does this value contain one of the secrets' (any spelling of it, case-insensitive)."""
    forms = {f for s in secrets if s for f in _forms(s)}
    return lambda obj: bool(forms) and any(f in json.dumps(obj, ensure_ascii=False).lower() for f in forms)


class _Lock:
    """A lock file next to the site file: one save at a time across processes and threads (E36). Best effort:
    after LOCK_WAIT_S the save goes ahead unlocked - losing what a run learned would be worse."""

    def __init__(self, path: Path):
        self.path, self.fd = str(path) + ".lock", None

    def __enter__(self):
        t0 = time.time()
        while time.time() - t0 < LOCK_WAIT_S:
            try:
                self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                return self
            except (FileExistsError, PermissionError):     # Windows: PermissionError while it is being deleted
                try:
                    if time.time() - os.path.getmtime(self.path) > LOCK_STALE_S:
                        os.remove(self.path)               # left behind by a process that died while saving
                        continue
                except OSError:
                    pass
                time.sleep(0.01)
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)
            try:
                os.remove(self.path)
            except OSError:
                pass


def _replace(src: Path, dst: Path) -> None:
    # Windows refuses to replace a file another process is reading at that moment (WinError 5): retry briefly
    for attempt in range(200):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 199:
                src.unlink(missing_ok=True)
                raise
            time.sleep(0.02)


class SiteMemory:
    def __init__(self, url_or_host: str, folder: Path | None = None):
        self.host = host_of(url_or_host) if ("/" in url_or_host or ":" in url_or_host) else url_or_host.lower()
        self.folder = Path(folder) if folder else memory_dir()
        self.file = self.folder / (re.sub(r"[^\w.-]", "_", self.host) + ".json")
        data = self._read()
        self.programs: list[dict] = data["programs"]
        self.pages: dict[str, dict] = data["pages"]
        self.decisions: dict[str, dict] = data["decisions"]
        self.skills: dict[str, str] = data["skills"]             # plan_lang `do` expansions ("host|sub-goal")
        # values typed into password-like fields during this process: used to scrub what is saved, never saved
        self._secrets: set[str] = set()

    def _read(self) -> dict:
        """The site file, cleaned: decision keys from before E36 lose their typed values, and programs that
        hold a literal password become templates (or are dropped)."""
        data = {}
        if self.file.exists():
            try:
                data = json.loads(self.file.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        if not isinstance(data, dict):
            data = {}
        programs: dict[tuple, dict] = {}
        for item in data.get("programs") or []:
            item = self._clean_program(item)
            if item is not None:
                k = _pkey(item)
                programs[k] = _merge_counts(programs[k], item) if k in programs else item
        decisions: dict[str, dict] = {}
        for k, d in (data.get("decisions") or {}).items():
            k = _migrate_dkey(k)
            decisions[k] = _merge_decision(decisions[k], d) if k in decisions else d
        return {"programs": list(programs.values()), "pages": data.get("pages") or {}, "decisions": decisions,
                "skills": data.get("skills") or {}}

    def _clean_program(self, item: dict) -> dict | None:
        if not isinstance(item, dict) or "goal_re" not in item:
            return None
        item.setdefault("verified", False)
        if item.get("program") and secret_values(item["program"]):
            new = self._make_item(item.get("goal", ""), item["program"], item["verified"])
            if new is not None:
                for c in ("wins", "fails", "last"):
                    new[c] = item.get(c, new[c])
            return new
        return item

    # ------------------------------------------------------------------ programs
    @staticmethod
    def _trusted(item: dict) -> bool:
        return item.get("wins", 0) > item.get("fails", 0)

    @staticmethod
    def _strong(item: dict) -> bool:
        """Verified by a check, or a candidate that won twice and never failed (E36)."""
        return bool(item.get("verified")) or (item.get("wins", 0) >= 2 and item.get("fails", 0) == 0)

    @staticmethod
    def _make_item(goal: str, program: str, verified: bool, secrets=()) -> dict | None:
        """A program item; secrets = values known to be secret (seen typed into a password field this run)."""
        hidden = {_unq(s) for s in secret_values(program)}
        hidden |= {s for s in secrets if s and _leaks([goal, program], [s])}
        goal_re, prog_t, kinds = make_template(goal, program, hidden)
        item = {"goal": goal, "goal_norm": norm_goal(goal), "program": program, "goal_re": goal_re,
                "program_t": prog_t, "kinds": kinds, "wins": 1, "fails": 0, "last": time.time(),
                "verified": bool(verified)}
        if hidden:
            # E36: a password is kept only as a slot; even the exact repeat comes back through the template
            masked = _mask(goal, hidden)
            item.update(goal=masked, goal_norm=norm_goal(masked), program="")
            if _leaks(item, hidden):
                return None                               # not a slot (not in the goal): do not store it at all
        return item

    def recall(self, goal: str) -> tuple[str, dict] | None:
        """A program for this goal: the same goal done before, or a template it fits. (program, item)
        A candidate (learned from an unchecked "done") is used only after 2 wins with no fail, or when no
        verified item fits (E36)."""
        g = norm_goal(goal)
        fits = []
        for item in self.programs:
            if not self._trusted(item):
                continue
            if item.get("program") and item["goal_norm"] == g:
                prog, rank = item["program"], 2
            else:
                prog = fill_template(goal, item["goal_re"], item["program_t"], item["kinds"]) \
                    if item.get("kinds") else None
                rank = 1
            if prog is not None:
                fits.append((rank, item, prog))
        if any(item.get("verified") for _, item, _ in fits):
            fits = [f for f in fits if self._strong(f[1])]
        if not fits:
            return None
        _, item, prog = max(fits, key=lambda f: (f[0], self._strong(f[1]),
                                                 f[1].get("wins", 0) - f[1].get("fails", 0), f[1].get("last", 0)))
        return prog, item

    def learn_program(self, goal: str, program: str, ok: bool, recalled: dict | None = None,
                      verified: bool = False) -> None:
        """After a run: ok = the task was done; verified = a check confirmed it (verify / expect_text), not only
        the planner's own "done". Unverified items are candidates (E36)."""
        verified = bool(ok and verified)
        if recalled is not None:
            recalled["wins" if ok else "fails"] = recalled.get("wins" if ok else "fails", 0) + 1
            recalled["last"] = time.time()
            if verified:
                recalled["verified"] = True
        self._secrets |= {_unq(s) for s in secret_values(program or "")}
        if not ok or not (program or "").strip():
            return
        item = self._make_item(goal, program, verified, self._secrets)
        if item is None:
            return
        key = _pkey(item)
        for it in self.programs:
            if _pkey(it) == key:
                if it is not recalled:
                    it["wins"] = it.get("wins", 0) + 1
                    it["last"] = time.time()
                if verified:
                    it["verified"] = True
                return
        self.programs.append(item)
        self._cap()

    def examples(self, goal: str, k: int = 3) -> list[tuple[str, str]]:
        """Programs of the most similar trusted goals (few-shot examples for the planner)."""
        q = words(goal)
        scored = []
        for item in self.programs:
            if not self._trusted(item):
                continue
            w = words(item["goal"])
            sim = len(q & w) / max(1, len(q | w))
            scored.append((sim, self._strong(item), item.get("last", 0), item["goal"], _shown_program(item)))
        scored.sort(reverse=True)
        return [(g, p) for sim, _, _, g, p in scored[:k] if sim > 0]

    # ------------------------------------------------------------------ pages
    def observe_page(self, url: str, labels: list[str]) -> None:
        key = path_pattern(url)
        page = self.pages.setdefault(key, {"seen": 0, "labels": {}, "example": _mask_url(url)})
        page["seen"] += 1
        page["last"] = time.time()
        for lab in labels:
            lab = " ".join(lab.split())[:60]
            if lab:
                page["labels"][lab] = page["labels"].get(lab, 0) + 1
        if len(page["labels"]) > MAX_LABELS * 2:              # keep the frequent ones
            page["labels"] = dict(sorted(page["labels"].items(), key=lambda kv: -kv[1])[:MAX_LABELS])
        self._cap()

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
        return path_pattern(url) + "|" + _ckey(command)

    def decision(self, url: str, command: str, risky: bool = False) -> dict | None:
        """The element that worked for this command here. risky: the caller knows the click commits or creates
        something; such labels (submit, pay, delete, send, create, add ...) are also recognised here. A risky
        decision is used only after 2 wins (E36: a wrong remembered commit is worse than a slow right one)."""
        d = self.decisions.get(self._dkey(url, command))
        if not d or not self._trusted(d):
            return None
        target = _ckey(command).split("|", 1)[1]
        if (risky or RISKY_LABEL.search(d.get("label", "")) or RISKY_LABEL.search(target)) and d.get("wins", 0) < 2:
            return None
        return d

    def learn_decision(self, url: str, command: str, role: str, label: str, nth: int, ok: bool) -> None:
        self._secrets |= _command_secrets(command, label)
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
        self._cap()

    # ------------------------------------------------------------------ storage
    def _merge(self, disk: dict) -> None:
        """Union with what is on disk now, by key, keeping the larger counters. In place: an Interpreter holds
        self.skills and run_task holds the recalled item."""
        mine = {_pkey(i): i for i in self.programs}
        for it in disk["programs"]:
            k = _pkey(it)
            if k in mine:
                _merge_counts(mine[k], it)
            else:
                self.programs.append(it)
                mine[k] = it
        for k, p in disk["pages"].items():
            cur = self.pages.get(k)
            if cur is None:
                self.pages[k] = p
                continue
            if p.get("last", 0) > cur.get("last", 0):
                cur["example"] = p.get("example", cur.get("example", ""))
            cur["seen"] = max(cur.get("seen", 0), p.get("seen", 0))
            cur["last"] = max(cur.get("last", 0), p.get("last", 0))
            labels = cur.setdefault("labels", {})
            for lab, n in (p.get("labels") or {}).items():
                labels[lab] = max(labels.get(lab, 0), n)
        for k, d in disk["decisions"].items():
            self.decisions[k] = _merge_decision(self.decisions[k], d) if k in self.decisions else d
        for k, v in disk["skills"].items():
            self.skills.setdefault(k, v)

    def _scrub(self) -> None:
        """E36: secrets typed during this process never reach the file - not in a page label (an input can show
        its value as its label), a decision, a skill (skills have no slots), or a program."""
        leaks = _leaker(self._secrets)
        kept = []
        for item in self.programs:
            if leaks(item) and item.get("program"):
                # e.g. the program typed into "the second box" and only the element said "Password": template it
                new = self._make_item(item.get("goal", ""), item["program"], item.get("verified", False), self._secrets)
                if new is not None:
                    for c in ("wins", "fails", "last"):
                        new[c] = item.get(c, new[c])
                    item.clear()
                    item.update(new)                       # in place: run_task may hold this item
            if not leaks(item):
                kept.append(item)
        self.programs[:] = kept
        for p in self.pages.values():
            p["labels"] = {lab: n for lab, n in p.get("labels", {}).items() if not leaks(lab)}
            p["example"] = _mask(p.get("example", ""), self._secrets)
        for k in [k for k, d in self.decisions.items() if leaks(k) or leaks(d)]:
            del self.decisions[k]
        for k in [k for k, body in self.skills.items() if leaks(k) or leaks(body) or secret_values(body)]:
            del self.skills[k]

    def _cap(self) -> None:
        if len(self.programs) > MAX_PROGRAMS:               # keep the trusted, verified and recent ones
            self.programs[:] = sorted(self.programs, key=lambda i: (self._trusted(i), bool(i.get("verified")),
                                                                   i.get("last", 0)))[-MAX_PROGRAMS:]
        if len(self.pages) > MAX_PAGES:
            for k in sorted(self.pages, key=lambda k: self.pages[k].get("last", 0))[:len(self.pages) - MAX_PAGES]:
                del self.pages[k]
        if len(self.decisions) > MAX_DECISIONS:
            for k in sorted(self.decisions, key=lambda k: self.decisions[k].get("last", 0))[:len(self.decisions) - MAX_DECISIONS]:
                del self.decisions[k]

    def save(self) -> None:
        """Write the site file. Another process (the extension server, the MCP server) may have saved since this
        one loaded: under a lock, read the file again and merge instead of overwriting it (E36)."""
        self.folder.mkdir(parents=True, exist_ok=True)
        with _Lock(self.file):
            self._merge(self._read())
            self._scrub()
            self._cap()
            tmp = self.file.with_name(f"{self.file.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps({"host": self.host, "programs": self.programs, "pages": self.pages,
                                       "decisions": self.decisions, "skills": self.skills}, indent=1,
                                      ensure_ascii=False), encoding="utf-8")
            _replace(tmp, self.file)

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
        Typed values in password-like fields are masked - in the command, the history and (E36) anywhere else in
        the row, the goal included."""
        if not examples:
            return
        for ex in examples:                                   # this run's secrets: typed into password-like fields
            els, t = ex.get("elements") or [], ex.get("target", -1)
            self._secrets |= _command_secrets(ex.get("command", ""), els[t][1] if 0 <= t < len(els) else "")
            for h in ex.get("history", []):
                head, _, tail = h.partition(" -> ")
                if SECRET.search(head) and tail.startswith("TYPE: ") and tail[6:].strip():
                    self._secrets.add(tail[6:].strip())
        self.folder.mkdir(parents=True, exist_ok=True)
        with open(self.folder / "_training.jsonl", "a", encoding="utf-8") as f:
            for ex in examples:
                ex = dict(ex, host=self.host, goal=goal, time=time.time())
                if ex.get("target", -1) >= 0 and SECRET.search(ex["elements"][ex["target"]][1] or ""):
                    ex["command"] = re.sub(r"^(type\s+).*?(\s+into\s+)", r"\1***\2", ex["command"], flags=re.I)
                # history lines "[input] Password -> TYPE: hunter2" carry typed values too
                ex["history"] = [re.sub(r"(-> TYPE: ).*", r"\1***", h) if SECRET.search(h.split(" -> ")[0]) else h
                                 for h in ex.get("history", [])]
                f.write(json.dumps(_scrub(ex, self._secrets), ensure_ascii=False) + "\n")

    def stats(self) -> dict:
        return {"programs": len(self.programs), "trusted": sum(map(self._trusted, self.programs)),
                "verified": sum(bool(i.get("verified")) for i in self.programs),
                "pages": len(self.pages), "decisions": len(self.decisions), "skills": len(self.skills)}
