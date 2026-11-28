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
    stored. A secret repeated in the goal (user name = password) is one slot plus back-references.
    Decision keys hold no typed values; secrets seen in a run are scrubbed from pages / decisions / skills.
  - bounded slots: a slot holds at most the original's words + 2 and no extra "and" / "," / ";"; a template
    needs >= 2 fixed words, so "add the red lamp and the blue mug" does not fit the one-item template.
  - trust: items learned from an unchecked "done" are candidates; they are recalled only after 2 wins with no
    fail, or when no verified item fits. A remembered commit/create-like click needs 2 wins.
  - save() merges with the file on disk under a lock file: the extension server and the MCP server can both write.

Review fixes (RESEARCH E39):
  - fuzzy (paraphrase) recall: particles (in / out / up / on / off / to / from ...) are content words, so "sign up",
    "log out", "check out", "turn off" never replay "log in", "check in", "turn on" ("go to" = "open" and "put ...
    in" = "add ... to" still fit); only strong items are used; a paraphrase fit's outcome is counted apart
    (fuzzy_wins / fuzzy_fails) and never untrusts the item's own goal.
  - slots: a click / open target or near anchor gains no negation, exclusion or quantifier ("do not archive",
    "everything besides X", "all X"); typed / searched / selected text is the user's data and keeps its "not".
    Values keep their own punctuation ("Secret!2024!", "'Bob's best friend'" -> Bob's best friend) and are
    escaped in the program; a recalled program that does not parse is skipped.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import unquote_plus, urlparse

ROOT = Path(__file__).resolve().parent.parent
NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10, "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
NUM_RE = r"(?:\d+|" + "|".join(sorted(NUM_WORDS, key=len, reverse=True)) + r")"
MAX_PROGRAMS, MAX_PAGES, MAX_LABELS, MAX_DECISIONS = 200, 60, 60, 2000
# password-like field names (E36): what is typed into them is masked and never stored literally. Narrow on purpose:
# "Token name", "Passenger", "Passport", "Card title", "Coupon code" are normal fields, and scrubbing their values
# deletes normal learning; CVC, security / verification / 6-digit codes are secrets too
SECRET = re.compile(r"pass(?:word|code|phrase)|passwd|\bpass\b|\bpwd\b|\bpin\b(?! ?code)|\bsecret\b|\bcvv2?\b|\bcvc2?\b|\bcsc\b"
                    r"|\botp\b|\b2fa\b|\bmfa\b|(?:security|verification|one ?time|auth\w*|access|sms|login|\d ?digit)"
                    r" code|card (?:number|no\b|#)|\b(?:api|private|access|secret) ?key\b"
                    r"|\btoken\b(?! (?:name|label|title|description|note|scope|type|expir))", re.I)
# E42 took "PIN code" out of SECRET (the postal code of an Indian address). E45 (integration findings 6, 13): that also
# un-masked "Card PIN code", "ATM PIN code", "Enter your 4-digit PIN code", "SIM PIN code" - their digits were stored
# in programs, decisions and training logs. A "PIN code" / "pincode" is postal only when no word says card, bank, SIM
# or app, and the rest of the name is postal ("delivery", "shipping", "area" ...) or filler ("Enter your PIN code").
# Any other word ("4-digit", "to confirm", "locker") keeps it secret: when unsure, mask.
PIN_CODE = re.compile(r"\bpin ?code\b", re.I)
PIN_STRONG = re.compile(r"\b(?:card|atm|debit|credit|transaction|txn|payment|upi|sim|bank|banking|account|wallet|"
                        r"security|secure|secret|mpin|tpin|login|unlock|password|app|phone|device|locker)\b", re.I)
PIN_POSTAL = re.compile(r"\b(?:deliver\w*|postal|post|shipping|ship|area|zip|address|locality|city|district|state|"
                        r"location|billing|pickup|courier|serviceab\w*|availability)\b", re.I)
PIN_FILLER = {"pin", "code", "pincode", "enter", "your", "the", "a", "an", "type", "please", "here", "required",
              "optional", "mandatory", "valid", "of", "for", "in", "number", "no"}
STOP = {"the", "a", "an", "to", "of", "and", "in", "on", "for", "with", "my", "me", "it", "then", "into", "from", "at"}
SLOT_EXTRA_WORDS = 2       # E36: a slot may hold the original value's word count + 2 words
SLOT_JOINS = (" and ", ",", ";")   # ... and none of these unless the original had it (one item, not two)
# E39 (review #10, #16): ... and a slot that names an element (a click / open target, a near anchor) gains no negation,
# exclusion or quantifier the original did not have: "do not archive" is not the value "archive", "everything except
# Red Lamp" / "everything besides Red Lamp" is the opposite of "Red Lamp", and "all Blue Mugs" is not one element.
# Typed, searched and selected values are the user's data ("My refund has not arrived yet"): not checked.
NEGATIONS = {"not", "no", "never", "none", "nor", "neither", "nothing", "except", "excepting", "excluding", "without",
             "but", "unless", "instead", "cannot", "dont", "doesnt", "didnt", "isnt", "arent", "wont", "shouldnt",
             "besides", "apart", "aside", "minus", "non", "barring"}
MID_EXCLUSIONS = {"bar", "save"}     # exclusions only inside a value ("everything bar X"); "Snack Bar", "Save draft"
QUANTIFIERS = {"everything", "anything", "all", "every", "each"}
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
            # a target (E41 re-review: of check / uncheck too - the planner writes those for checkboxes now) ...
            re.compile(r'^\s*(?:click|open|check|uncheck)(?:\s+next)?\s+"((?:[^"\\]|\\.)*)"', re.M),
            re.compile(r'\bnear\s+"((?:[^"\\]|\\.)*)"')]                                  # ... or an anchor
UI_WORDS = {"log", "login", "logout", "sign", "signin", "signup", "up", "in", "out", "submit", "search", "next", "previous",
            "prev", "back", "add", "to", "cart", "checkout", "check", "ok", "continue", "save", "cancel", "close", "buy",
            "now", "menu", "home", "settings", "more", "open", "play", "pause", "send", "post", "delete", "remove",
            "edit", "view", "details", "show", "all", "go", "the", "my", "account", "profile", "register", "apply",
            "filter", "sort", "confirm", "yes", "no", "done", "finish", "start", "new", "create", "update", "subscribe"}
TYPED = re.compile(r'^\s*type\s+"((?:[^"\\]|\\.)*)"\s+into\s+"((?:[^"\\]|\\.)*)"', re.M)


def _unq(s: str) -> str:
    return s.replace('\\"', '"').replace("\\\\", "\\")


def is_secret_field(name: str) -> bool:
    """A password-like field name: a label, a program's field or a URL parameter ("new_password", "apiKey" and
    "access-token" are read as words)."""
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", name or "")
    s = " ".join(re.sub(r"[_.-]+", " ", s).split())
    return bool(SECRET.search(s)) or (bool(PIN_CODE.search(s)) and _pin_code_secret(s))


def _pin_code_secret(s: str) -> bool:
    """A field named "... PIN code ..." (E45): a card / ATM / SIM PIN unless the name is postal or only filler."""
    if PIN_STRONG.search(s):
        return True
    if PIN_POSTAL.search(s):
        return False
    return bool(set(re.findall(r"[a-z0-9]+", s.lower())) - PIN_FILLER)


def secret_values(program: str) -> set[str]:
    """Values a program types into password-like fields, as written in the program (quotes escaped).
    A {n} placeholder is a slot, not a value."""
    return {v for v, field in TYPED.findall(program)
            if v and not re.fullmatch(r"\{\d+\}", v) and is_secret_field(_unq(field))}


def _command_secrets(command: str, label: str = "") -> set[str]:
    """The value of plan_lang's unquoted "type V into F" when F (or the element typed into) is password-like.
    Every " into " is tried as the split: the field's name may contain "into" too ("Log into account")."""
    m = re.match(r"^\s*type\s+(.+?)\s*$", command or "", re.I | re.S)
    out = set()
    for cut in re.finditer(r"\s+into\s+", m.group(1) if m else "", re.I):
        v, field = m.group(1)[:cut.start()].strip(), m.group(1)[cut.end():]
        if is_secret_field(field) or is_secret_field(label):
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


def _strings(obj):
    """The strings inside a JSON-like value. E36: dict keys and numbers are not data - a 3-digit secret must not
    match a timestamp ("last": 1795810737.674276 holds "427"), nor a secret "label" every decision's key name."""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, (list, tuple)):
        for x in obj:
            yield from _strings(x)
    elif isinstance(obj, dict):
        for x in obj.values():
            yield from _strings(x)


def _leaker(secrets):
    """A test 'does this value contain one of the secrets' (any spelling of it, case-insensitive, in its strings;
    a decision key is a string, checked on its own)."""
    forms = {f for s in secrets if s for f in _forms(s)}
    if not forms:
        return lambda obj: False
    return lambda obj: any(f in json.dumps(s, ensure_ascii=False)[1:-1].lower() for s in _strings(obj) for f in forms)


def _leaks(obj, secrets) -> bool:
    return _leaker(secrets)(obj)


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


URL_PARAM = re.compile(r"([?&#;])([^=&#;?/]+)=([^&#;]*)")


def _mask_url(url: str) -> str:
    """Parameters with password-like names are masked: in the query (a GET login form) and, E36, in the fragment
    (an OAuth redirect's #access_token=...). The rest of the address is kept as it was."""
    return URL_PARAM.sub(lambda m: m.group(1) + m.group(2) + "=" + (
        "***" if m.group(3) and is_secret_field(unquote_plus(m.group(2))) else m.group(3)), url or "")


def _shape(value: str) -> str:
    """What a secret slot keeps of its value: the word count and any "and" / "," / ";" (for the slot guard)."""
    return " ".join("and" if w.lower() == "and" else re.sub(r"[^,;]+", "*", w) for w in value.split()) or "*"


def _qualifiers(text: str) -> set[str]:
    """The negation, exclusion and quantifier words of a value ("don't", "except", "all but", "other than",
    "non-Red Lamp", "everything bar X")."""
    ws = [w.strip(",.;:!?\"'()[]").lower().replace(chr(0x2019), "'") for w in text.split()]   # typographic apostrophe
    out = {w for w in ws if w in NEGATIONS or w in QUANTIFIERS or re.fullmatch(r"[a-z]+n't", w)}
    out |= {"non" for w in ws if w.startswith("non-")}
    out |= {w for w in ws[1:-1] if w in MID_EXCLUSIONS}
    return out | {"other than" for a, b in zip(ws, ws[1:]) if (a, b) == ("other", "than")}


def _slot_fits(val: str, orig: str, element: bool = True) -> bool:
    """E36: one value, not a list - no more than the original's words + 2, no new "and" / "," / ";".
    E39: a value that names an element (element=True) has no negation, exclusion or quantifier word the original
    did not have, unless that word is the whole value (an option labelled "Never" / "No" / "All")."""
    if len(val.split()) > len(orig.split()) + SLOT_EXTRA_WORDS:
        return False
    v, o = f" {val.lower()} ", f" {orig.lower()} "
    return all(j not in v or j in o for j in SLOT_JOINS) and \
        (not element or len(val.split()) < 2 or _qualifiers(val) <= _qualifiers(orig))


def _names_element(prog_t: str, n: int) -> bool:
    """Slot {n} of a program template names an element of the page: a click / open target or a near anchor
    (DATA_POS[2:]), not only text that is typed, searched or selected (E39 re-review)."""
    ph = "{" + str(n) + "}"
    return any(ph in v for rx in DATA_POS[2:] for v in rx.findall(prog_t))


def _esc(value: str) -> str:
    """A value from the user's goal as the inside of a program string (E39, review #22: 'search for "red shoes"'
    gave search ""red shoes"", which does not parse)."""
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _end_bang(tail: str, secret: bool) -> str:
    """What a value at the END of the goal keeps of the sentence punctuation after it (E39, review #21): a full stop
    or "?" ends the sentence, but a password's "!" is kept - common in passwords, rare at the end of a command."""
    return re.match(r"!*", tail).group() if secret else ""


def _fixed_words(goal_re: str, n_slots: int) -> int:
    """Words of a goal template outside its slots."""
    s = re.sub(r"\(\?P=s\d+\)", " ", goal_re)                  # a repeated secret's back-reference is a slot too
    for n in range(n_slots):
        s = s.replace(f"(?P<s{n}>{NUM_RE})", " ").replace(f"(?P<s{n}>.+?)", " ")
    return len(re.findall(r"[a-z0-9]+", re.sub(r"\\(.)", r"\1", s)))


def _whole_word_at(g: str, v: str, taken: list[bool]) -> list[int]:
    """Where v is in g as whole words ("Lamp" inside "Lamps" is not), in order, not overlapping a slot."""
    out, i = [], g.find(v)
    while i >= 0:
        j = i + len(v)
        if not any(taken[i:j]) and not (i > 0 and g[i - 1].isalnum()) and not (j < len(g) and g[j].isalnum()) \
                and not (out and i < out[-1] + len(v)):
            out.append(i)
        i = g.find(v, i + 1)
    return out


def _slot_values(program: str, g: str) -> list[str]:
    vals = set()
    for rx in DATA_POS:
        for v in rx.findall(program):
            ws = re.findall(r"[a-z0-9]+", v.lower())
            if len(v) < 2 or not ws or all(w in UI_WORDS for w in ws):
                continue
            nums = re.findall(r"\d+", v)
            if nums and len(v.split()) > 1 and \
                    all(re.search(r"(?<![a-z0-9])" + n + r"(?![a-z0-9])", g) for n in nums):
                # E38 (bench ak-open-episode): in "Episode 5" only the number varies - slotting the whole value left
                # "open {0} {1}" (too little fixed text, no template); now "open {0} episode {1}"
                vals.update(nums)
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
    slots: list[tuple] = []                     # (start, end, kind, value, value id, is a back-reference) in g
    taken = [False] * len(g)
    kinds: list[str] = []
    vals: list[str] = []
    for vid, v in enumerate(values):
        at = _whole_word_at(g, v.lower(), taken)       # whole words only: "Lamp" inside "Lamps" is not a slot
        if not at:
            continue
        is_secret = _unq(v).lower() in secret
        kind = "secret:" + _shape(v) if is_secret else "text:" + v
        # E36: a secret leaves no literal copy in the template - its other copies in the goal ("username admin and
        # password admin", practice task 6) are back-references to its slot. A repeated text value stays literal.
        for k, i in enumerate(at if is_secret else at[:1]):
            for p in range(i, i + len(v)):
                taken[p] = True
            slots.append((i, i + len(v), kind, v, vid, k > 0))
    counts = {int(m[1]) for m in REPEAT.findall(program)}       # numbers used as `repeat N` counts
    for m in re.finditer(r"\b" + NUM_RE + r"\b", g):
        if any(taken[m.start():m.end()]) or _num(m.group()) not in counts:
            continue
        for k in range(m.start(), m.end()):
            taken[k] = True
        slots.append((m.start(), m.end(), "num:" + str(_num(m.group())), m.group(), -1, False))
    slots.sort(key=lambda s: s[0])                  # a value's first copy (its slot) comes before its back-references
    # E36: too little fixed text ("{0}", "buy {0}") would fit almost any goal - no template then
    fixed = "".join(" " if taken[k] else g[k] for k in range(len(g)))
    if len(re.findall(r"[a-z0-9]+", fixed)) < MIN_FIXED_WORDS:
        slots = []
    # the goal template (regex) and the program template ({0}, {1} ...)
    parts, last, group = [], 0, {}
    for a, b, kind, v, vid, ref in slots:
        parts.append(re.escape(g[last:a]))
        if ref:
            parts.append(f"(?P=s{group[vid]})")
        else:
            n = group[vid] = len(kinds)
            parts.append(f"(?P<s{n}>{NUM_RE})" if kind.startswith("num:") else f"(?P<s{n}>.+?)")
            kinds.append(kind)
            vals.append(v)
        last = b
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


def _orig_words(kind: str) -> int:
    """Words of a slot's original value (a secret keeps only its shape)."""
    if kind.startswith("num:"):
        return 1
    return max(1, len(kind.split(":", 1)[1].split()))


def _resplit_adjacent(goal_re: str, kinds: list[str], vals: dict) -> dict:
    """E42 (bench shop-checkout): slots separated only by spaces ("... {state} {pin}") are split lazily by the regex
    ("Uttar" | "Pradesh 226001"); split their joint text again by the original values' word counts."""
    for a, b in re.findall(r"\(\?P<s(\d+)>[^)]*\)\\ \(\?P<s(\d+)>", goal_re):
        a, b = int(a), int(b)
        if a not in vals or b not in vals:
            continue
        words = (vals[a] + " " + vals[b]).split()
        na, nb = _orig_words(kinds[a]), _orig_words(kinds[b])
        if len(words) == na + nb and len(vals[a].split()) != na:
            vals[a], vals[b] = " ".join(words[:na]), " ".join(words[na:])
    return vals


def fill_template(goal: str, goal_re: str, prog_t: str, kinds: list[str]) -> str | None:
    # E36: also checked here, so templates saved before the guard existed cannot fit everything
    if kinds and _fixed_words(goal_re, len(kinds)) < MIN_FIXED_WORDS:
        return None
    g = norm_goal(goal)
    m = re.match(goal_re, g)
    if m is None:
        return None
    out = prog_t
    vals = _resplit_adjacent(goal_re, kinds, {n: m.group(f"s{n}") for n in range(len(kinds))})
    for n, kind in enumerate(kinds):
        val = vals[n]
        if kind.startswith("num:"):
            num = _num(val)
            if num is None:
                return None
            val = str(num)
        else:
            orig = kind.split(":", 1)[1]
            if not _slot_fits(val, orig, _names_element(prog_t, n)):  # E36: one value, not "X and Y"
                return None
            # the user's spelling of the value, from the original goal (the match is on the lower-cased goal)
            found = list(re.finditer(r"(?<![A-Za-z0-9])" + re.escape(val) + r"(?![A-Za-z0-9])", goal, re.I))
            spelt = [s.group() for s in found]
            if kind.startswith("text:") and val == " ".join(orig.lower().split()):
                val = orig      # E36: the value the verified run used - its spelling ("Student"), not the goal's
            else:
                if kind.startswith("secret:") and len(set(spelt)) > 1:
                    return None  # E36: passwords are case-sensitive; "Bob ... bob" does not fit one slot typed twice
                if spelt:
                    val = spelt[0]
                    tail = goal[found[-1].end():]
                    if len(found) == 1 and m.end(f"s{n}") == len(g) and re.fullmatch(r"[\s.!?]*", tail):
                        val += _end_bang(tail, kind.startswith("secret:"))   # E39: "password Secret!2024!"
                val = _esc(val)                                       # E39: a quote in the goal stays a quote
        out = out.replace("{" + str(n) + "}", val)
    return out


# ----------------------------------------------------------------------------- fuzzy recall (E38, bench F2)
# Paraphrased goals ("show me the Clothing category" after "open the Bags category") miss the exact template. They
# may still reuse it when the words line up: the slots are the parts that differ, and every OTHER difference is a
# filler word or a synonym from this short list - so "remove the Red Lamp" can never reuse "add the {0} to the cart".
# E39: particles and negations are never filler ("sign up" is not "log in", "do not archive" is not "archive").
SYNONYMS = {"show": "open", "view": "open", "display": "open", "visit": "open", "go": "open", "navigate": "open",
            "launch": "open", "browse": "open", "sign": "log", "signin": "login", "put": "add", "place": "add",
            "find": "search", "look": "search", "lookup": "search", "choose": "select", "pick": "select",
            "set": "change", "switch": "change", "turn": "change", "make": "change", "enter": "type", "fill": "type",
            "press": "click", "tap": "click", "hit": "click", "buy": "purchase", "page": "section", "tab": "section",
            "area": "section", "panel": "section"}
FILLER = {"please", "now", "then", "also", "just", "me", "my", "i", "want", "would", "like", "can", "you", "could",
          "for", "using", "via", "as", "by", "so", "that", "this", "its", "your", "our", "some", "any"}
# E39 (review #4, #9, #17): particles carry the meaning - "sign up" / "log out" are not "log in", "check out" is not
# "check in", "move from" is not "move to", "turn off" is not "turn on". They are never filler in a fuzzy fit (some
# are STOP words for the similarity of `examples`), and never become the edge of a slot value.
PARTICLES = {"in", "out", "up", "down", "on", "off", "to", "from", "into", "onto", "over"}
# E39 re-review: two harmless particle differences of the E38 / bench F2 synonyms. The "to" right after a goal's
# leading go / navigate / head / switch is part of the verb ("go to the Clothing category" = "open the ..."); after a
# leading add / put / place, "in" / "into" / "onto" mean "to" ("put the Blue Mug in the cart" = "add ... to the cart")
GO_VERBS = {"go", "navigate", "head", "switch"}
ADD_TO = {"in": "to", "into": "to", "onto": "to"}
PUNCT = ",.;:!?\"'()[]"
_CLOSE = {'"': '"', "'": "'", "(": ")", "[": "]"}


def _tokens(text: str) -> list[str]:
    return [t.strip(PUNCT) for t in text.split() if t.strip(PUNCT)]


def _spans(text: str) -> list[tuple[int, int]]:
    """Where each of _tokens(text) is in text, punctuation included (slot values are cut from the goal itself)."""
    return [(m.start(), m.end()) for m in re.finditer(r"\S+", text) if m.group().strip(PUNCT)]


def _quotes(v: str, ch: str) -> int:
    """How many of ch in v are quote marks: an apostrophe between two letters ("Bob's", "don't") is not one."""
    return len(re.findall(r"(?<![A-Za-z0-9])'|'(?![A-Za-z0-9])", v)) if ch == "'" else v.count(ch)


def _stray(v: str, ch: str) -> bool:
    """The quote / bracket ch at an edge of v has no partner in v."""
    if ch in "\"'":
        return _quotes(v, ch) % 2 == 1
    op, cl = ("(", ")") if ch in "()" else ("[", "]")
    return v.count(op) > v.count(cl) if ch == op else v.count(cl) > v.count(op)


def _clean_value(v: str, at_end: bool, secret: bool) -> str:
    """A slot value cut from the user's goal (E39, review #21: "Secret!2024!" was typed as "Secret!2024"). Its own
    punctuation stays ("Secret!2024!", "Dr. Martens", '5"x7"'); the goal's goes: a separator or full stop after it,
    quotes or brackets around it, and at the end of the goal the sentence's "!" / "?" (see _end_bang)."""
    v = " ".join(v.split())
    if at_end:
        tail = re.search(r"[.!?]*$", v).group()
        v = v[:len(v) - len(tail)] + _end_bang(tail, secret)
    while v:
        o, c = v[0], v[-1]
        if c in ",;:.":
            v = v[:-1]
        elif len(v) > 1 and o in _CLOSE and c == _CLOSE[o] and not _stray(v[1:-1], c) \
                and (o not in "\"'" or not _quotes(v[1:-1], o)):
            return v[1:-1]                                    # '"Secret!"', "(Secret?)", "'Bob's best friend'"
        elif o in "\"'([" and _stray(v, o):
            v = v[1:]
        elif c in "\"')]" and _stray(v, c):
            v = v[:-1]                                        # "(password Admin@123)" -> Admin@123
        else:
            break
    return v


def _canon(w: str) -> str:
    w = w.lower()
    return SYNONYMS.get(w, w)


def _quiet(w: str) -> bool:
    w = w.lower()
    return (w in STOP or w in FILLER) and w not in PARTICLES


def _verb_particles(toks: list[str]) -> tuple[list[str], list[int]]:
    """Tokens for the fuzzy comparison: the "to" of a leading go / navigate / head / switch dropped, and after a
    leading add / put / place "in" / "into" / "onto" read as "to" (see GO_VERBS). Also which tokens are kept."""
    lead = next((i for i, t in enumerate(toks) if not _quiet(t)), None)
    if lead is None or toks[lead].startswith("{"):
        return list(toks), list(range(len(toks)))
    keep = [i for i in range(len(toks)) if not (i == lead + 1 and toks[i] == "to" and toks[lead] in GO_VERBS)]
    add = _canon(toks[lead]) == "add"
    return [ADD_TO.get(toks[i], toks[i]) if add else toks[i] for i in keep], keep


def _template_tokens(item: dict) -> list[str] | None:
    """The item's goal as tokens with its slots as "{n}" (a secret's copies are all the same "{n}")."""
    toks = [t.lower() for t in _tokens(item.get("goal_norm", ""))]
    for n, kind in enumerate(item.get("kinds") or []):
        ph = "{" + str(n) + "}"
        if kind.startswith("text:"):
            vt = [t.lower() for t in _tokens(kind[5:])]
            at = next((i for i in range(len(toks) - len(vt) + 1) if toks[i:i + len(vt)] == vt), None)
            if not vt or at is None:
                return None
            toks[at:at + len(vt)] = [ph]
        elif kind.startswith("secret:"):
            idx = [i for i, t in enumerate(toks) if t == "***"]
            if not idx:
                return None
            for i in idx:
                toks[i] = ph
        elif kind.startswith("num:"):
            at = next((i for i, t in enumerate(toks) if _num(t) == int(kind[4:])), None)
            if at is None:
                return None
            toks[at] = ph
    return toks


def fuzzy_fill(goal: str, item: dict) -> str | None:
    """Fill the item's program template from a PARAPHRASED goal, or None when the alignment is not clean."""
    import difflib
    kinds = item.get("kinds") or []
    T = _template_tokens(item)
    if not kinds or T is None:
        return None
    spans = _spans(goal)
    g0 = [goal[i:j].strip(PUNCT).lower() for i, j in spans]     # the goal's tokens; g: as compared (go to, put in)
    T = _verb_particles(T)[0]
    g, keep = _verb_particles(g0)
    spans, g0 = [spans[k] for k in keep], [g0[k] for k in keep]
    content = [t for t in T if not t.startswith("{") and not _quiet(t)]
    matched, values = 0, {}
    sm = difflib.SequenceMatcher(None, T, g, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            matched += sum(1 for t in T[i1:i2] if not t.startswith("{") and not _quiet(t))
            continue
        phs = [t for t in T[i1:i2] if t.startswith("{")]
        lits = [t for t in T[i1:i2] if not t.startswith("{")]
        if len(set(phs)) > 1:
            return None                                       # two slots in one changed region: ambiguous
        seg = list(range(j1, j2))
        extra = seg
        if phs:
            n = int(phs[0][1:-1])
            if n >= len(kinds):
                return None
            lit_c = {_canon(t) for t in lits}
            a, b = 0, len(seg)                                # the value: the region minus filler / synonyms at its edges
            while a < b and (_quiet(g[seg[a]]) or _canon(g[seg[a]]) in lit_c):
                a += 1
            while b > a and (_quiet(g[seg[b - 1]]) or _canon(g[seg[b - 1]]) in lit_c):
                b -= 1
            if a == b:
                return None
            # E39 (review #17): a particle at the edge of the value belongs to the verb ("turn off" + "dark mode");
            # a particle that is the whole value is an option's label ("set the switch to On")
            vt = [g0[k] for k in seg[a:b]]
            ot = [t.lower() for t in _tokens(kinds[n][5:])] if kinds[n].startswith("text:") else []
            if len(vt) > 1 and ((vt[0] in PARTICLES and ot[:1] != vt[:1]) or
                                (vt[-1] in PARTICLES and ot[-1:] != vt[-1:])):
                return None
            # E39 (review #21): the value as the user wrote it, cut from the goal - not the punctuation-stripped tokens
            val = _clean_value(goal[spans[seg[a]][0]:spans[seg[b - 1]][1]], at_end=seg[b - 1] == len(g) - 1,
                               secret=kinds[n].startswith("secret:"))
            if not val or values.get(n, val) != val:
                return None                                   # a repeated secret must be the same value
            values[n] = val
            extra = seg[:a] + seg[b:]
        if sorted(_canon(t) for t in lits if not _quiet(t)) != sorted(_canon(g[k]) for k in extra if not _quiet(g[k])):
            return None                                       # a real difference ("add" vs "remove", "in" vs "up")
    if len(values) != len(kinds) or (content and matched < max(1, (len(content) + 1) // 2)):
        return None
    out = item["program_t"]
    for n, kind in enumerate(kinds):
        val = values[n]
        if kind.startswith("num:"):
            num = _num(val)
            if num is None:
                return None
            val = str(num)
        elif not _slot_fits(val, kind.split(":", 1)[1], _names_element(item["program_t"], n)):
            return None                                       # E36 size guard; E39 no negation ("never archive")
        else:
            val = _esc(val)                                   # E39 (review #22): '5"x7" frames' stays one string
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


def _plan_lang():
    """plan_lang, imported on first use (E39): plan_lang never has to import this module at load time."""
    try:
        if __package__:
            from . import plan_lang
        else:
            import plan_lang
        return plan_lang
    except ImportError:
        return None


def _parses(program: str) -> bool:
    """E39 (review #22): a recalled program that does not parse is not recalled (it would raise before the run is
    learned, so it was never demoted and every repeat crashed the same way)."""
    pl = _plan_lang()
    if pl is None:
        return True
    try:
        pl.parse(program)
        return True
    except Exception:
        return False


def _canonical(program: str) -> str:
    pl = _plan_lang()
    if pl is not None:
        try:
            return pl.to_text(pl.parse(program))
        except Exception:
            pass
    return "\n".join(ln.rstrip() for ln in program.strip().splitlines() if ln.strip())


FUZZY_COUNTS = ("fuzzy_wins", "fuzzy_fails")          # E39: outcomes of paraphrase (fuzzy) fits, kept apart


def _copy_counts(new: dict, old: dict) -> None:
    for c in ("wins", "fails", "last") + FUZZY_COUNTS:
        if c in old:
            new[c] = old[c]


def _merge_counts(into: dict, other: dict) -> dict:
    """Two copies of one item (this process's and the file's): keep the larger counters (E36)."""
    for c in ("wins", "fails", "last"):
        into[c] = max(into.get(c, 0), other.get(c, 0))
    for c in FUZZY_COUNTS:
        if c in into or c in other:
            into[c] = max(into.get(c, 0), other.get(c, 0))
    if "verified" in into or "verified" in other:
        into["verified"] = bool(into.get("verified") or other.get("verified"))
    return into


def _merge_decision(a: dict, b: dict) -> dict:
    if (a.get("role"), a.get("label"), a.get("nth")) == (b.get("role"), b.get("label"), b.get("nth")):
        return _merge_counts(a, b)
    return a if a.get("last", 0) >= b.get("last", 0) else b      # another element won since: the newer one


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
                _copy_counts(new, item)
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

    @staticmethod
    def _fuzzy_ok(item: dict) -> bool:
        """E39 (review #9, #19): paraphrase fits only from a strong item (verified, or 2 wins and no fail - one
        unchecked "done" is not enough), and not after a paraphrase fit of it failed more often than it worked."""
        return SiteMemory._strong(item) and item.get("fuzzy_fails", 0) <= item.get("fuzzy_wins", 0)

    @staticmethod
    def _exact_fit(goal: str, item: dict) -> tuple[int, str] | None:
        """(rank, program) when the goal is the item's own goal (2) or fits its template regex (1) and the
        program parses; None otherwise (no fit, or only a paraphrase fit)."""
        if item.get("program") and item["goal_norm"] == norm_goal(goal):
            rank, prog = 2, item["program"]
        elif item.get("kinds"):
            rank, prog = 1, fill_template(goal, item["goal_re"], item["program_t"], item["kinds"])
        else:
            return None
        return (rank, prog) if prog is not None and _parses(prog) else None

    def recall(self, goal: str) -> tuple[str, dict] | None:
        """A program for this goal: the same goal done before, or a template it fits. (program, item)
        A candidate (learned from an unchecked "done") is used only after 2 wins with no fail, or when no
        verified item fits (E36)."""
        fits = []
        for item in self.programs:
            if not self._trusted(item):
                continue
            hit = self._exact_fit(goal, item)
            if hit is not None:
                fits.append((hit[0], item, hit[1]))
        if not fits:
            # E38 (bench F2): no exact repeat and no template regex fits - a paraphrase may still line up
            for item in self.programs:
                if self._trusted(item) and self._fuzzy_ok(item) and item.get("kinds"):
                    prog = fuzzy_fill(goal, item)
                    if prog is not None and _parses(prog):
                        fits.append((0, item, prog))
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
        if recalled is not None and self._exact_fit(goal, recalled) is None:
            # E39 (review #19): a paraphrase (fuzzy) fit is weaker evidence than the item's own goal or template -
            # a failure must not make a verified program untrusted for its own goal. Its outcome only decides
            # whether the item serves paraphrases again, and only an unpatched replay counts as a win.
            if not ok:
                recalled["fuzzy_fails"] = recalled.get("fuzzy_fails", 0) + 1
            else:
                fill = fuzzy_fill(goal, recalled)
                if fill is not None and _canonical(fill) == _canonical(program or ""):
                    recalled["fuzzy_wins"] = recalled.get("fuzzy_wins", 0) + 1
                    recalled["last"] = time.time()
        elif recalled is not None:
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

    def note_typed(self, command: str, label: str = "") -> None:
        """One action of the run, whatever its outcome: a value typed into a password-like element is a secret of
        this process from now on (E36). For callers that learn no decision from a failed run - a `do` expansion is
        stored in skills before the run ends, so its password must be known to the scrub anyway."""
        self._secrets |= _command_secrets(command, label)

    def learn_decision(self, url: str, command: str, role: str, label: str, nth: int, ok: bool) -> None:
        self.note_typed(command, label)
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
        self._secrets |= self._skill_secrets()
        leaks = _leaker(self._secrets)
        kept = []
        for item in self.programs:
            if leaks(item) and item.get("program"):
                # e.g. the program typed into "the second box" and only the element said "Password": template it
                new = self._make_item(item.get("goal", ""), item["program"], item.get("verified", False), self._secrets)
                if new is not None:
                    _copy_counts(new, item)
                    item.clear()
                    item.update(new)                       # in place: run_task may hold this item
            if not leaks(item):
                kept.append(item)
        self.programs[:] = kept
        for p in self.pages.values():
            p["labels"] = {lab: n for lab, n in p.get("labels", {}).items() if not leaks(lab)}
            p["example"] = _mask(_mask_url(p.get("example", "")), self._secrets)     # also files from before E36
        for k in [k for k, d in self.decisions.items() if leaks(k) or leaks(d)]:
            del self.decisions[k]
        for k in [k for k, body in self.skills.items() if leaks(k) or leaks(body) or secret_values(body)]:
            del self.skills[k]

    def _skill_secrets(self) -> set[str]:
        """Values a skill types into a field it names differently from the password-like element ("second box" for
        "Password second box"): a field whose words all belong to a password-like label seen on this site. E36: a
        `do` expansion is stored before the run ends, and a failed run learns no decision that would show it."""
        labels = [words(lab) for p in self.pages.values() for lab in p.get("labels", {}) if is_secret_field(lab)]
        out = set()
        for body in self.skills.values() if labels else ():
            for v, field in TYPED.findall(body):
                fw = words(_unq(field))
                if v and fw and any(fw <= lw for lw in labels):
                    out.add(_unq(v))
        return out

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
                if is_secret_field(head) and tail.startswith("TYPE: ") and tail[6:].strip():
                    self._secrets.add(tail[6:].strip())
        self.folder.mkdir(parents=True, exist_ok=True)
        with open(self.folder / "_training.jsonl", "a", encoding="utf-8") as f:
            for ex in examples:
                ex = dict(ex, host=self.host, goal=goal, time=time.time())
                if "url" in ex:                                # E36: the address too (?token=..., #access_token=...)
                    ex["url"] = _mask_url(ex["url"])
                if ex.get("target", -1) >= 0 and is_secret_field(ex["elements"][ex["target"]][1]):
                    ex["command"] = re.sub(r"^(type\s+).*?(\s+into\s+)", r"\1***\2", ex["command"], flags=re.I)
                # history lines "[input] Password -> TYPE: hunter2" carry typed values too
                ex["history"] = [re.sub(r"(-> TYPE: ).*", r"\1***", h) if is_secret_field(h.split(" -> ")[0]) else h
                                 for h in ex.get("history", [])]
                f.write(json.dumps(_scrub(ex, self._secrets), ensure_ascii=False) + "\n")

    def stats(self) -> dict:
        return {"programs": len(self.programs), "trusted": sum(map(self._trusted, self.programs)),
                "verified": sum(bool(i.get("verified")) for i in self.programs),
                "pages": len(self.pages), "decisions": len(self.decisions), "skills": len(self.skills)}
