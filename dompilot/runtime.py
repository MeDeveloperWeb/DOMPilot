r"""
Phase 5: the runtime loop.  extract -> model -> act (or hand back) -> wait -> repeat.

    .venv\Scripts\python dompilot\runtime.py https://the-internet.herokuapp.com/login ^
        "type tomsmith into the username field" ^
        "type SuperSecretPassword! into the password field" ^
        "click the login button" --show

Each command stands in for what the planner (Phase 6) will send. For every command:
1. extract the page's interactive elements                        (extractor.py)
2. big page (> 50 elements)? keep the 50 sharing most words       (shortlist.py, RESEARCH E8)
3. model -> element + op + value; confidence calibrated           (calibrate.py, RESEARCH E5)
4. same-label links to the same address count as ONE choice (their probabilities add up);
   same-label elements that lead to different places stay ambiguous -> low confidence
5. act only if calibrated confidence >= threshold; otherwise stop and hand back to the
   planner with the reason and the top candidates ("defer")
6. wait for the page to settle; add the action to the history ("Previous: ...")

Only run it on sites made for automation practice (the-internet.herokuapp.com,
saucedemo.com, books.toscrape.com, ...) unless you mean every click.
"""

import argparse
import json
import math
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_prep import make_instruction                                   # noqa: E402
from laya_adapter import decide as laya_decide, value_from               # noqa: E402
from extractor import Element, extract, locate, normalize_url                                 # noqa: E402
from official_eval import run_model                                      # noqa: E402
from predict import element_lines, is_virtual, load                                  # noqa: E402
from shortlist import has_overlap, shortlist                             # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
# 2026-11-26 (Prakash, HANDOFF §4): Laya replaces MiniLM as DOMPilot's decision model.
# --ckpt checkpoints/run4/checkpoints/best.pt still runs the MiniLM model (v1) for comparisons.
# E53 (2026-12-12): the default executor is the v5 fine-tune of Laya (E51: 85 vs 73/115 on unseen-website steps,
# p = 0.0018; E53: equal end to end). Without that folder (a fresh clone) it falls back to base laya-browser.
# DOMPILOT_CKPT chooses any Laya folder for every entry point - rollback: DOMPILOT_CKPT=checkpoints/laya-browser
LAYA_BASE = ROOT / "checkpoints" / "laya-browser"
LAYA_V5 = ROOT / "checkpoints" / "laya_ft_v5" / "laya-dompilot"
DEFAULT_CKPT = (Path(os.environ["DOMPILOT_CKPT"]) if os.environ.get("DOMPILOT_CKPT")
                else LAYA_V5 if (LAYA_V5 / "model.safetensors").exists() else LAYA_BASE)
MINILM_CKPT = ROOT / "checkpoints" / "run4" / "checkpoints" / "best.pt"   # DOMPilot v1 (MiniLM-L6)
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
SHORTLIST_K = 50
REPR_ROLE = {"input": "textbox", "select": "combobox"}   # Mind2Web's role names in the history
# RESEARCH E16: softmax always picks *something*. When the commanded element is not on the page,
# v1 still acted on another one 37% of the time (val). The raw cross-encoder score of the best
# element is an absolute relevance score (AUROC 0.954 vs 0.872), but its scale depends on how the
# command is phrased: at 3.0 it blocked 8/46 correct live commands. Compromise at 0.0: val false
# acts on absent targets 37% -> 22% for 1.4% fewer present acts; blocks 2/46 live commands and
# every absent live probe (all <= -2.3). A learned "none" answer (v1.5) should replace this.
ACT_LOGIT = 0.0
FOUND_LOGIT = 3.0      # `if found "<label>"`: live probes present 4.3-8.9 (full labels), absent <= -2.3
# Laya's gates (same roles as above, on laya's probabilities / raw target scores): set from live
# present/absent probes (dompilot/laya_gates.py, RESEARCH E27); laya_gates.json overrides these.
LAYA_TAU, LAYA_ACT_LOGIT, LAYA_FOUND_LOGIT = 0.30, -99.0, -99.0
# RESEARCH E29: Laya reads at most ~30 elements per question well (with 50, the option labels fill its
# 768-token head budget and the command itself is cut to ~18 tokens); bigger lists are split in chunks
# of 30. Page text: 300 chars (same picks as 1,200, 17% faster).
LAYA_SHORTLIST_K, LAYA_TEXT_CHARS = 30, 300
VERB_OP = [(re.compile(r"^(type|enter|input|write|fill|search)\b", re.I), "TYPE"),
           (re.compile(r"^(select|choose)\b", re.I), "SELECT"),
           (re.compile(r"^(click|open|press|tap|go to|follow|check|uncheck|toggle)\b", re.I), "CLICK")]


def op_of(command: str):
    """The operation a command names by its first verb (plan-language statements always do), else None."""
    c = command.strip()
    return next((op for rx, op in VERB_OP if rx.search(c)), None)


STOP_WORDS = {"the", "a", "an", "to", "of", "for", "on", "in", "and", "or", "button", "link", "page", "this", "that", "it"}
# RESEARCH E41 (dq-date-picker): "20th" is the word "20" - `click "20"` shares a word with "Choose ..., May 20th, 2025"
ORDINAL = re.compile(r"\b(\d+)(?:st|nd|rd|th)\b")


def words(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", ORDINAL.sub(r"\1", text.lower())) if w not in STOP_WORDS}


def numbers(text: str) -> set:
    """RESEARCH E41: the numbers a label or command names, as numbers ("Episode 250" -> {250}, "May 20th, 2025" ->
    {20, 2025}, "1,000" -> {1000}, "2.0" == 2, "001-100" -> {1, 100})."""
    out = set()
    for tok in re.findall(r"\d+(?:[.,]\d+)*", text):
        flat = tok.replace(",", "")
        try:
            out.add(float(flat))
        except ValueError:                               # "1.2.3": a version, each part a number
            out.update(float(p) for p in flat.split(".") if p)
    return out


def numbers_fit(want: set, got: set) -> bool:
    """A command's numbers fit a label's when one set holds the other ("Episode 5" / "Episode 5 (2009)", "Season 2
    Episode 5" / "Episode 5"); no numbers on either side says nothing. "May 20th, 2025" / "May 28th, 2025" (20 vs 28)
    and "Episode 250" / "130 Episode 130" do not fit."""
    return not want or not got or want <= got or got <= want


# Re-review of E41: amounts are no identity - a price changes with the billing period ("Pro ₹499 / month" is the card
# "Pro ₹4,790 / year" on the yearly view). A number with a currency sign or code, or with a price unit after it.
_NUM = r"\d[\d,]*(?:\.\d+)?"
_SIGN = r"[₹$€£¥₩₽₺₦฿₫₱]"
_CODE = r"(?:rs|inr|usd|eur|gbp|aud|cad|jpy|cny|npr)"
AMOUNT = re.compile(rf"(?:{_SIGN}|\b{_CODE}\.?)\s*{_NUM}"                  # ₹499, $9.99, Rs. 199, INR 499
                    rf"|{_NUM}\s*(?:{_SIGN}|{_CODE}\b)"                     # 499 ₹, 10 EUR
                    rf"|{_NUM}\s*(?:/|\bper\b|\ba\b)\s*(?:mo|month|yr|year|annum|wk|week|day|hr|hour|night|user|seat"
                    r"|person)s?\b", re.I)                                  # 499 / month, 9 per user
# the words a date grid's days differ in besides their numbers ("Choose Wednesday, May 21st" / "Choose Tuesday, May 27th")
DATE_WORDS = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "mon", "tue", "tues", "wed",
              "thu", "thur", "thurs", "fri", "sat", "sun", "january", "february", "march", "april", "may", "june",
              "july", "august", "september", "october", "november", "december", "jan", "feb", "mar", "apr", "jun",
              "jul", "aug", "sep", "sept", "oct", "nov", "dec"}


def id_numbers(text: str) -> set:
    """The numbers that can name an element (numbers() without amounts: prices, per-month rates)."""
    return numbers(AMOUNT.sub(" ", text))


def _series_shape(text: str):
    t = AMOUNT.sub(" ", text)
    return {w for w in words(t) if not w.isdigit()}, len(re.findall(r"\d+(?:[.,]\d+)*", t)), numbers(t)


def numbered_series(a: str, b: str) -> bool:
    """Re-review of E41: two labels of one numbered series - the same words apart from their numbers (or, in a date
    grid, a weekday / month name), as many numbers, other numbers: "Episode 130" / "Episode 131", "2" / "3", "Order
    #1234" / "Order #1235", "Choose Wednesday, May 21st, 2025" / "Choose Tuesday, May 27th, 2025". Not series: "May
    2025" / a day of May (fewer numbers), "Cart (3)" / "Notifications 5", "Starter 5 users" / "Growth 20 users"."""
    wa, ca, na = _series_shape(a)
    wb, cb, nb = _series_shape(b)
    return bool(ca and ca == cb and na != nb and (wa == wb or (wa & wb and (wa ^ wb) <= DATE_WORDS)))


def _flat(s: str) -> str:
    return " ".join(s.split()).casefold()


def typed_kept(typed: str, got: str, kind: str = "text") -> bool:
    """RESEARCH E41 (uitp-overlapped): does a field that was filled with `typed` hold it (`got`, read back)? Pages
    format what is typed, so this compares loosely: spaces and case, the letters and digits alone (phone masks
    "(987) 654-3210", card groups), the same number ("1,000.00", "₹ 1,000", "05"), the same digit groups in another
    order (a date mask), a completion or prefix around the typed text ("Ind" -> "India", "+91 98765..."), a masked
    display ("•••• 1234"); a password field (kind "password") only by its length. False = the page dropped or changed
    the text (cleared it, cut it, kept another value)."""
    if kind == "password":
        return len(got) == len(typed)
    a, b = _flat(typed), _flat(got)
    if not a:
        return not b
    alnum = lambda s: re.sub(r"[\W_]+", "", s)          # noqa: E731
    ca, cb = alnum(a), alnum(b)
    if a == b or b.startswith(a) or b.endswith(a) or (ca and (ca == cb or cb.startswith(ca) or cb.endswith(ca))):
        return True
    num = lambda s: re.fullmatch(r"\D{0,5}?(-?\d[\d,\s]*(?:\.\d+)?)\D{0,5}", s)  # noqa: E731
    ma, mb = num(a), num(b)
    if ma and mb:
        try:
            if float(re.sub(r"[,\s]", "", ma.group(1))) == float(re.sub(r"[,\s]", "", mb.group(1))):
                return True
        except ValueError:
            pass
    ga, gb = re.findall(r"\d+", a), re.findall(r"\d+", b)
    if len(ga) >= 2 and sorted(map(int, ga)) == sorted(map(int, gb)):
        return True
    masked = len(re.findall(r"[•●∙*]", b)) >= 2 and not re.search(r"[•●∙*]", a)
    return bool(masked and alnum(re.sub(r"[•●∙*]", "", b)) in ca)


class ActionFailed(Exception):
    """RESEARCH E41: the browser could not do the action; str(e) says why in words. plan_lang shows the planner the
    type's name ("the browser could not do it: NotEnabled"), so each reason Playwright waits for has its own type."""


class NotVisible(ActionFailed):
    """the element stayed hidden (or outside the page's visible area)"""


class NotEnabled(ActionFailed):
    """the element stayed disabled (or not editable)"""


class NotStable(ActionFailed):
    """the element kept moving (an animation)"""


class NotAttached(ActionFailed):
    """the element was removed from the page (re-rendered) and a fresh read has no copy to use instead"""


class Covered(ActionFailed):
    """another element stayed on top of it"""


class TextNotKept(ActionFailed):
    """the field does not hold the typed text after typing (the page cleared, cut or rejected it)"""


# Playwright's call log -> the reason it waited (the last one logged wins: it is the state when time ran out)
WAIT_REASONS = [
    (re.compile(r"element is not visible|element is outside of the viewport"), NotVisible, "is not visible"),
    (re.compile(r"element is not enabled|element is disabled"), NotEnabled, "is not enabled (disabled)"),
    (re.compile(r"element is not editable"), NotEnabled, "is not editable"),
    (re.compile(r"element is not stable"), NotStable, "is still moving (not stable)"),
    (re.compile(r"element is not attached|element was detached|not attached to the DOM"), NotAttached,
     "was removed from the page"),
    (re.compile(r"intercepts pointer events"), Covered, "is covered by another element"),
]


def _timed_out(e: Exception) -> bool:
    return "Timeout" in type(e).__name__


def _done_already(e: Exception) -> bool:
    """Re-review of E41: Playwright clicked and then ran out of time waiting for the navigation the click started
    (a slow 204 reply, a file download: it never commits). The click happened - it must never be done again."""
    msg = str(e)
    return "action done" in msg or "waiting for scheduled navigations" in msg


def explain(e: Exception, el) -> Exception:
    """A Playwright timeout as the reason it waited for (ActionFailed subclass, Playwright's first line kept: "Timeout
    ..."), or e itself when its log names none. A locator that never resolved = the element is gone."""
    msg = str(e)
    best = None
    for rx, cls, why in WAIT_REASONS:
        hits = list(rx.finditer(msg))
        if hits and (best is None or hits[-1].start() > best[0]):
            best = (hits[-1].start(), cls, why)
    if best is None and _timed_out(e) and "waiting for" in msg and "resolved to" not in msg:
        best = (0, NotAttached, "is no longer on the page")
    if best is None:
        return e
    _, cls, why = best
    first = msg.strip().splitlines()[0] if msg.strip() else type(e).__name__
    return cls(f'{type(e).__name__}: the {el.role} "{el.label[:50]}" {why} - {first[:120]}')


# E41 (uitp-overlapped): is the element on top at its centre (elementFromPoint is it or inside it)? If not, centre it
# - scrollIntoView also scrolls nested scroll boxes - and test again. true / false; a box-less element: true.
_JS_ON_TOP = """(el) => {
  const root = el.getRootNode && el.getRootNode().elementFromPoint ? el.getRootNode() : document;
  const top = () => {
    const rects = [...el.getClientRects()].filter((r) => r.width >= 1 && r.height >= 1).slice(0, 4);
    if (!rects.length) return true;
    return rects.some((r) => {
      const x = r.left + r.width / 2, y = r.top + r.height / 2;
      if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) return false;
      const t = root.elementFromPoint(x, y);
      return !!t && (t === el || el.contains(t));
    });
  };
  if (top()) return true;
  el.scrollIntoView({ block: 'center', inline: 'center' });
  return top();
}"""
# E41: what a filled field holds now - the element Playwright's fill retargets to (a <label>'s control)
_JS_FIELD = """(el) => {
  const lab = el.closest && el.closest('label');
  const t = el.matches('input, textarea, [contenteditable]') || el.isContentEditable ? el : (lab && lab.control) || el;
  if (t.matches('input, textarea')) return { kind: (t.getAttribute('type') || 'text').toLowerCase(), value: t.value };
  if (t.isContentEditable) return { kind: 'editable', value: t.innerText };
  return null;
}"""
# E36: the events of a real click at the element's centre (the extension's actInPage)
_JS_CLICK = """el => { const r = el.getBoundingClientRect();
  const o = { bubbles: true, cancelable: true, composed: true, view: window, button: 0,
              clientX: r.x + r.width / 2, clientY: r.y + r.height / 2,
              pointerType: 'mouse', pointerId: 1, isPrimary: true };
  el.dispatchEvent(new PointerEvent('pointerdown', o)); el.dispatchEvent(new MouseEvent('mousedown', o));
  el.dispatchEvent(new PointerEvent('pointerup', o)); el.dispatchEvent(new MouseEvent('mouseup', o));
  el.dispatchEvent(new MouseEvent('click', o)); }"""


def _present(loc) -> bool:
    try:
        return loc.count() > 0
    except Exception:
        return False


def _on_top(loc):
    """True / False (covered even after centring) / None (could not test)."""
    try:
        return loc.evaluate(_JS_ON_TOP, timeout=2000)
    except Exception:
        return None


def _norm_label(s: str) -> str:
    return " ".join(s.lower().split())


def _kind(e) -> str:
    """Which copies stand in for each other: text fields, dropdowns, and everything clicked."""
    return e.role if e.role in ("input", "select") else "other"


def page_copy(els, el):
    """RESEARCH E41 (F11, yt-channel-tab, settings-duplicate): among the same-label copies of `el` (any role of its
    kind), the one outside the page's chrome (header / nav / footer, the collector's `chrome` flag) when exactly one
    is - the channel's "Shorts" tab, not the sidebar's "Shorts" link; the player's "Settings", not the masthead's.
    None when there are no copies, or zero / several page copies."""
    copies = [e for e in els if _kind(e) == _kind(el) and _norm_label(e.label) == _norm_label(el.label)]
    main = [e for e in copies if not getattr(e, "chrome", False)]
    return main[0] if len(copies) > 1 and len(main) == 1 else None


def is_laya(ckpt) -> bool:
    return Path(ckpt).is_dir() and (Path(ckpt) / "model.safetensors").exists()


# RESEARCH E36: the no-overlap defer's score - as low as a masked option in Laya's head, so every score gate
# (act_logit, found_logit) reads it as "not on the page". Finite: results are sent as JSON (-inf is not JSON).
NO_OVERLAP_LOGIT = -1e4


def laya_stats(path: str, r: dict | None = None, model=None) -> dict:
    """RESEARCH E36: what one decision cost Laya, for interpreter stats and run traces. path: exact / no-overlap
    (no model call) / model / cache (every forward pass answered from Laya's cache). r: laya_adapter.decide's result."""
    r = r or {}
    if path == "model" and r.get("passes") and r.get("cached") == r.get("passes"):
        path = "cache"
    return {"laya_path": path, "laya_ms": r.get("ms", 0), "laya_questions": r.get("questions", 0),
            "laya_seqs": r.get("seqs", 0), "laya_passes": r.get("passes", 0), "laya_tokens_sum": r.get("tokens_sum", 0),
            "laya_tokens_max": r.get("tokens_max", 0), "laya_cached": r.get("cached", 0),
            "laya_short": bool(r.get("short", False)), "laya_int8": bool(getattr(model, "int8", False))}


class Runtime:
    def __init__(self, ckpt: Path = DEFAULT_CKPT, target_error: str = "0.05", int8: bool = False):
        ckpt = Path(ckpt)
        self.laya = None
        self.history: list[str] = []
        self.page_url = self.page_title = self.page_text = ""   # set by callers without a page (laya reads them)
        if is_laya(ckpt):
            from laya_model import load_laya
            # Prakash's laptop shuts down when every core runs flat out: cap the threads (16 logical CPUs)
            self.laya = load_laya(ckpt, threads=int(os.environ.get("DOMPILOT_THREADS", "6")))
            self.laya.config.max_options = LAYA_SHORTLIST_K
            self.laya.config.page_text_chars = min(self.laya.config.page_text_chars, LAYA_TEXT_CHARS)
            self.a, self.b = 1.0, 0.0                           # identity until laya is calibrated
            self.tau, self.act_logit, self.found_logit = LAYA_TAU, LAYA_ACT_LOGIT, LAYA_FOUND_LOGIT
            gates = ckpt / "laya_gates.json"
            if gates.exists():
                g = json.loads(gates.read_text(encoding="utf-8"))
                self.tau, self.act_logit, self.found_logit = g["tau"], g["act_logit"], g["found_logit"]
            self.virtual = False                                # `do` -> LLM expansion
            return
        self.model, self.collate, _ = load(ckpt, int8=int8)
        cal = json.loads((ckpt.parent / "calibration_valfit.json").read_text(encoding="utf-8"))
        self.a, self.b = cal["platt_a"], cal["platt_b"]
        self.tau = cal["thresholds"][target_error][0]          # act-or-defer line (E5)
        self.act_logit, self.found_logit = ACT_LOGIT, FOUND_LOGIT  # absence gates (E16)
        self.virtual = is_virtual(ckpt)                         # v1.5: model can answer done / none

    def calibrated(self, p: float) -> float:
        p = min(max(p, 1e-6), 1 - 1e-6)
        return 1 / (1 + math.exp(-(self.a * math.log(p / (1 - p)) + self.b)))

    def decide(self, page, command: str, elements=None) -> dict:
        """Look at the page and decide one action. Does not touch the page.
        elements: pass the list the planner saw, so both talk about the same numbers."""
        if elements is None:
            elements = extract(page)
        if not elements:
            return {"status": "defer", "reason": "no interactive elements on the page"}
        if self.laya is not None:
            hit = self.exact_match(command, elements)
            if hit is not None:
                op, el = hit
                value = value_from(command) if op in ("TYPE", "SELECT") else ""
                return {"command": command, "status": "act", "op": op, "value": value, "element": el,
                        "confidence": 1.0, "model": "exact", "model_ms": 0, "elements_on_page": len(elements),
                        "elements_scored": 0, "top": [(el, 1.0)], "ranking": [(el, 1.0)], "p_op": 1.0,
                        "top_logit": 99.0, "mismatch": False, "p_done": None, "p_none": None,
                        "reason": "exact label match", **laya_stats("exact", model=self.laya)}
        lines = element_lines(elements)
        idx = list(range(len(elements)))
        k = LAYA_SHORTLIST_K if self.laya is not None else SHORTLIST_K
        if len(elements) > k and has_overlap(command, lines):
            idx = shortlist(command, lines, k)
        sub = [elements[i] for i in idx]
        if self.laya is not None:
            return self._decide_laya(page, command, elements, sub)
        if self.virtual:                                 # same two lines as in training (data_prep)
            sub += [Element(index=-1, role="done", label="the goal is already complete", selector=""),
                    Element(index=-2, role="none", label="nothing on this page matches", selector="")]
        sub_lines = element_lines(sub)

        instruction = make_instruction(command, self.history)
        t0 = time.perf_counter()
        action, order, _, raw = run_model(self.model, self.collate, instruction, sub_lines)
        ms = (time.perf_counter() - t0) * 1000

        logits = raw["elem_logits"]
        m = max(logits)
        probs = [math.exp(x - m) for x in logits]
        total = sum(probs)
        probs = [p / total for p in probs]
        real = [j for j, e in enumerate(sub) if e.index >= 0]
        top = max(logits[j] for j in real)                # best REAL element's raw score (E16 gate)
        p_virtual = {e.role: probs[j] for j, e in enumerate(sub) if e.index < 0}
        op_logits = raw["op_logits"]
        op_top = max(op_logits)
        p_op = 1 / sum(math.exp(x - op_top) for x in op_logits)

        el = sub[action["target"]]
        same = [j for j, e in enumerate(sub) if e.role == el.role and e.label.lower() == el.label.lower()]
        if el.href:   # same label + same address = same choice
            group = [j for j in same if sub[j].href == el.href]
        else:
            group = [action["target"]]
        p_elem = sum(probs[j] for j in group)
        confidence = self.calibrated(p_elem * p_op)

        result = {"command": command, "op": action["op"], "value": action["value"],
                  "element": el, "confidence": round(confidence, 3), "threshold": round(self.tau, 3),
                  "elements_on_page": len(elements), "elements_scored": len(sub), "model_ms": round(ms),
                  "top": [(sub[j], round(probs[j], 3)) for j in order[:3]],
                  "ranking": [(sub[j], probs[j]) for j in order if sub[j].index >= 0],  # plan_lang "next"
                  "p_op": p_op, "top_logit": round(top, 3),
                  "p_done": p_virtual.get("done"), "p_none": p_virtual.get("none")}
        if el.index < 0:                                  # v1.5 answered "done" or "none"
            result["status"] = el.role
            result["reason"] = ("the goal looks complete on this page" if el.role == "done"
                                else "nothing on this page matches the command")
        elif confidence >= self.tau and top >= self.act_logit:
            result["status"] = "act"
        else:
            result["status"] = "defer"
            if confidence >= self.tau:                   # confident only relative to weak options
                result["reason"] = (f"the best match is weak (score {top:.1f} < {self.act_logit}): "
                                    "the element may not be on this page")
            elif len(same) - len(group) > 0:
                where = "lead to different places" if el.href else "and the command doesn't say which one"
                result["reason"] = f"{len(same)} elements are named \"{el.label}\" {where}"
            else:
                result["reason"] = "not sure enough"
        return result

    @staticmethod
    def exact_match(command: str, elements) -> tuple | None:
        """RESEARCH E34: the command names a label that exactly ONE element has (or several copies that lead to the
        same place) with a fitting role -> that element, no model needed. (op, element) or None."""
        m = re.match(r"\s*(click|open|type|select)\s+(.+)$", command, re.I | re.S)
        if not m or os.environ.get("DOMPILOT_EXACT", "1") == "0":
            return None
        verb, rest = m.group(1).lower(), m.group(2)
        if verb == "type":
            parts = re.split(r"\s+into\s+", rest, maxsplit=1, flags=re.I)
            target, op, roles = (parts[1] if len(parts) == 2 else ""), "TYPE", {"input"}
        elif verb == "select":
            parts = re.split(r"\s+from\s+", rest, maxsplit=1, flags=re.I)
            target, op, roles = (parts[1] if len(parts) == 2 else ""), "SELECT", {"select"}
        else:
            target, op, roles = rest, "CLICK", None                 # anything but a text field
        norm = lambda s: " ".join(s.lower().split()).strip(' "')     # noqa: E731
        t = norm(target)
        if not t or t in ("the search box", "search box"):
            return None
        hits = [e for e in elements if norm(e.label) == t and (e.role in roles if roles else e.role != "input")]
        if not hits:
            return None
        if len({e.href or f"#{e.index}" for e in hits}) != 1:
            # E41 (F11): clicked copies in the page's header / nav / footer and exactly one in the page itself -> that
            # one (not for fields: `type ... into "Search"` keeps asking which search box)
            main = [e for e in hits if not getattr(e, "chrome", False)]
            return (op, main[0]) if op == "CLICK" and len(main) == 1 else None
        return op, hits[0]

    def _decide_laya(self, page, command: str, elements, sub) -> dict:
        """Laya (laya-browser) picks the element: one pass over the shortlisted elements. If the command
        names its operation (plan language always does), only that operation's target question is asked.
        Laya writes no values: TYPE / SELECT values are read from the command (laya_adapter.value_from)."""
        hint = op_of(command)
        rest = re.sub(r"^\s*\S+", "", command)
        asked = words(rest)
        if hint == "CLICK" and asked and self._shares_no_word(rest, sub):
            return self._defer_no_overlap(command, elements, sub)
        url, title, text = self.page_url, self.page_title, self.page_text
        if page is not None:
            try:
                url, title = page.url, page.title()
                text = page.inner_text("body", timeout=3000)
            except Exception:
                pass
        # RESEARCH E36 A/B: DOMPILOT_LAYA_SHORT=1 / 0 forces the request without / with the rules text
        short = {"1": True, "0": False}.get(os.environ.get("DOMPILOT_LAYA_SHORT", ""))
        r = laya_decide(self.laya, [(e.role, e.label) for e in sub], command, self.history,
                        url=url, title=title, text=" ".join(text.split()), op_hint=hint, short=short)
        probs = r["elem_p"]
        order = sorted(range(len(sub)), key=lambda j: -probs[j])
        result = {"command": command, "threshold": round(self.tau, 3), "elements_on_page": len(elements),
                  "elements_scored": len(sub), "model_ms": round(r["ms"]), "model": "laya",
                  "top": [(sub[j], round(probs[j], 3)) for j in order[:3]],
                  "ranking": [(sub[j], probs[j]) for j in order],          # already includes p(op)
                  "p_op": 1.0, "p_op_laya": r["p_op"], "top_logit": round(r["top_logit"], 3),
                  "p_done": None, "p_none": None, **laya_stats("model", r, self.laya)}
        if r["target"] is None:                                # laya: DONE / BLOCKED / WAIT / SCROLL_*
            result.update(op=r["op"], value="", element=sub[order[0]], confidence=round(r["p_op"], 3),
                          status="done" if r["op"] == "DONE" else "defer",
                          reason=f"Laya answered {r['op']} (no element to act on)")
            return result
        target = r["target"]
        el = sub[target]
        op = r["op"]
        value = (value_from(command) or r["select_value"]) if op in ("TYPE", "SELECT") else ""
        # RESEARCH E41 (F11): same-label copies of any role, exactly one outside the page's header / nav / footer ->
        # that one; the label is what Laya was sure of (its copies' probabilities add up), the chrome says which copy
        main = page_copy(sub, el) if op == "CLICK" and _kind(el) == "other" else None
        if main is not None:
            target = next(j for j, e in enumerate(sub) if e is main)
            el = main
        same = [j for j, e in enumerate(sub) if e.role == el.role and e.label.lower() == el.label.lower()]
        if main is not None:
            same = [target]                                   # the chrome copies are no other choice
            group = [j for j, e in enumerate(sub) if _kind(e) == _kind(el) and _norm_label(e.label) == _norm_label(el.label)]
        else:
            group = [j for j in same if sub[j].href == el.href] if el.href else [target]
        confidence = self.calibrated(min(1.0, sum(probs[j] for j in group)))
        result.update(op=op, value=value, element=el, confidence=round(confidence, 3))
        # RESEARCH E28: Laya is a policy ("advance the goal"), not a finder: after a failed login,
        # "open shopping cart" clicked Login at 0.95. A click command must share a word with the label.
        no_word = bool(hint == "CLICK" and asked and not asked & words(el.label))
        # RESEARCH E41 (dq-date-picker, ak-episode-range): numbered near-duplicates share every word but the number -
        # "May 20th" clicked "May 28th" at 0.91, "Episode 250" clicked "130 Episode 130" at 0.70. A click's numbers
        # must fit the label's (numbers_fit), else defer. With no element of those numbers on the page the score says
        # "not on the page" (as the no-overlap skip does), so `if found`, `next` and `near` read it as absent.
        # Re-review: only where the number tells copies apart - the label is one of a numbered series on the page
        # (numbered_series: other days, episodes, pages); amounts never count (id_numbers). A price or a count that
        # changed ("Pro ₹499 / month" -> "Pro ₹4,790 / year", "Cart (2)" -> "Cart (3)") is still the same element.
        want = id_numbers(rest) if hint == "CLICK" and not no_word else set()
        bad_number = bool(want and not numbers_fit(want, id_numbers(el.label))
                          and any(e is not el and numbered_series(el.label, e.label) for e in elements))
        result["mismatch"] = no_word or bad_number
        if no_word:
            result["status"] = "defer"
            result["reason"] = f'Laya picked "{el.label[:40]}", which shares no word with the command'
        elif bad_number:
            result["status"] = "defer"
            # the elements that do have the number: all of the command's numbers ("May 2025" holds only some of
            # "May 20th, 2025" - a heading, not the day), or fewer for a copy of the picked series ("Season 2 Episode
            # 5" is the season's "Episode 5")
            fit = [e for e in elements if asked & words(e.label) and id_numbers(e.label)
                   and (want <= id_numbers(e.label)
                        or (numbered_series(el.label, e.label) and numbers_fit(want, id_numbers(e.label))))]
            if fit:
                shown = ", ".join(f'"{e.label[:50]}"' for e in fit[:3])
                result["reason"] = f'Laya picked "{el.label[:40]}", whose number differs from the command (the page has {shown})'
            else:
                result["top_logit"] = NO_OVERLAP_LOGIT
                result["reason"] = (f'Laya picked "{el.label[:40]}", whose number differs from the command; no element '
                                    "on the page has that number")
        elif op in ("TYPE", "SELECT") and not value:
            result["status"], result["reason"] = "defer", f"Laya chose {op} but the command has no value to {op.lower()}"
        elif len(same) - len(group) > 0:
            # identical copies (5 x "Add to cart") and the command doesn't say which: never guess one
            # (E30: "open Cart" clicked a random "Add to cart" at 0.16). `next` / `near` handle lists.
            result["status"] = "defer"
            where = "lead to different places" if el.href else "and the command doesn't say which one"
            result["reason"] = f"{len(same)} elements are named \"{el.label}\" {where}"
        elif confidence >= self.tau and r["top_logit"] >= self.act_logit:
            result["status"] = "act"
        else:
            result["status"] = "defer"
            if confidence >= self.tau:
                result["reason"] = (f"the best match is weak (score {r['top_logit']:.1f} < {self.act_logit}): "
                                    "the element may not be on this page")
            elif len(same) - len(group) > 0:
                where = "lead to different places" if el.href else "and the command doesn't say which one"
                result["reason"] = f"{len(same)} elements are named \"{el.label}\" {where}"
            else:
                result["reason"] = "not sure enough"
        return result

    @staticmethod
    def _shares_no_word(asked_text: str, sub) -> bool:
        """RESEARCH E36: no candidate label shares a word with the CLICK's asked words -> the word guard (E28) refuses
        whatever Laya picks, so the defer is known before the model runs (that run cost 4-11 s on big pages: with no
        overlap there is no shortlist and every element is scored in chunks). Checked on every element of sub with
        the guard's words() minus "it": plan_lang._found's own word check keeps "it", and a skip must be "not found"
        there too. Pages with only <select>s keep the model: there Laya picks the operation itself."""
        if os.environ.get("DOMPILOT_NOOVERLAP", "1") == "0" or not any(e.role != "select" for e in sub):
            return False
        both = lambda s: {w for w in re.findall(r"[a-z0-9]+", ORDINAL.sub(r"\1", s.lower()))  # noqa: E731
                          if w not in STOP_WORDS - {"it"}}
        asked = both(asked_text)
        return not any(asked & both(e.label) for e in sub)

    def _defer_no_overlap(self, command: str, elements, sub) -> dict:
        """The result the model path gives for such a CLICK (status defer, mismatch), with a score below every gate:
        plan_lang._found says no, _next / _near / _act fail the same way, _near's anchor falls back to page text."""
        return {"command": command, "threshold": round(self.tau, 3), "elements_on_page": len(elements),
                "elements_scored": 0, "model_ms": 0, "model": "laya",
                "top": [(e, 0.0) for e in sub[:3]], "ranking": [(e, 0.0) for e in sub],
                "p_op": 1.0, "p_op_laya": 1.0, "top_logit": NO_OVERLAP_LOGIT, "p_done": None, "p_none": None,
                "op": "CLICK", "value": "", "element": sub[0], "confidence": 0.0, "mismatch": True, "status": "defer",
                "reason": "no element on the page shares a word with the command",
                **laya_stats("no-overlap", model=self.laya)}

    def decide_on(self, command: str, element) -> dict:
        """Slow path: the planner chose the element itself (after a defer).
        DOMPilot still reads op + value for that one element from the command."""
        if self.laya is not None:
            op = op_of(command) or ("TYPE" if element.role == "input" and value_from(command) else "CLICK")
            return {"command": command, "op": op, "value": value_from(command) if op != "CLICK" else "",
                    "element": element, "status": "act", "chosen_by": "planner"}
        instruction = make_instruction(command, self.history)
        action, _, _, _ = run_model(self.model, self.collate, instruction, element_lines([element]))
        return {"command": command, "op": action["op"], "value": action["value"], "element": element,
                "status": "act", "chosen_by": "planner"}

    @staticmethod
    def _press(loc, timeout: int, patient: bool = True) -> None:
        """One click on loc. patient = the first try: Playwright waits for a cover to go away. A retry (it waited
        already) script-clicks an element that is still covered at once."""
        if not patient and _on_top(loc) is False:
            loc.evaluate(_JS_CLICK, timeout=2000)
            return
        try:
            loc.click(timeout=timeout)
        except Exception as e:
            if _done_already(e):
                # re-review of E41: clicked, only its navigation is still pending (a slow 204 or download reply) -
                # done; the settle after the action waits for that navigation, a retry would press it twice
                return
            # E36: an ad overlay or an open dropdown covers the element (demoqa ads, YouTube suggestions)
            # and Playwright will not click through it -> click it once like the extension does (actInPage:
            # the events of a real click at the element's centre), instead of failing into an LLM patch.
            # E41: not when the element is gone (re-rendered meanwhile) - the caller reads the page again
            if "intercepts pointer events" not in str(e) or not _present(loc):
                raise
            try:                                       # 2 s, not Playwright's 30 s
                loc.evaluate(_JS_CLICK, timeout=2000)
            except Exception:
                raise e from None

    @staticmethod
    def _find_again(page, el, seen):
        """RESEARCH E41 (yt-subtitles-language): the element was re-rendered (it lost its stamp) or its click timed
        out: read the page again and take the same copy - role + label + frame, and its place among the copies in
        `seen` (the list the decision was made on). None when that is not clear (the copies changed) or it is gone."""
        key = lambda e: (e.role, _norm_label(e.label), getattr(e, "frame", ""))     # noqa: E731
        same = [e for e in (seen or []) if key(e) == key(el)]
        nth = next((n for n, e in enumerate(same) if e.index == el.index), None)
        try:
            fresh = extract(page)
        except Exception:
            return None
        copies = [e for e in fresh if key(e) == key(el)]
        if len(copies) == 1 and len(same) <= 1:
            pick = copies[0]
        elif nth is not None and len(copies) == len(same):
            pick = copies[nth]
        else:
            return None
        loc = locate(page, pick)
        return loc if _present(loc) else None

    def _click(self, page, el, loc, seen, failed=None) -> None:
        """E41: a click that times out before Playwright could do it (or whose element is already gone: `failed`) is
        tried once more on the same copy read again (3 s); what still fails raises the reason Playwright waited for
        (explain). A click done whose navigation is slow is done (_press: never a second press)."""
        if failed is None:
            try:
                self._press(loc, 5000)
                return
            except Exception as e:
                if not _timed_out(e):
                    raise
                failed = e
        again = self._find_again(page, el, seen)
        if again is None:
            why = failed if isinstance(failed, ActionFailed) else explain(failed, el)
            if why is failed:
                raise failed
            raise why from failed
        try:
            again.scroll_into_view_if_needed(timeout=3000)
            self._press(again, 3000, patient=False)
        except Exception as e:
            why = explain(e, el) if _timed_out(e) else e
            if why is e:
                raise
            raise why from e

    @staticmethod
    def _check_typed(loc, el, value: str) -> None:
        """E41 (uitp-overlapped): read the field back after typing. A page that cleared, cut or rejected the text raises
        TextNotKept (a StepFailed for the planner) instead of a silent success; typed_kept forgives formatting. A
        password's text is never shown, only its length."""
        try:
            got = loc.evaluate(_JS_FIELD, timeout=2000)
        except Exception:                              # replaced meanwhile: nothing to compare
            return
        if not got:
            return
        now = got.get("value") or ""
        if typed_kept(value, now, got.get("kind", "")):
            return
        if got.get("kind") == "password":
            raise TextNotKept(f"the page did not keep the typed text; the password field holds {len(now)} characters, "
                              f"not {len(value)}")
        raise TextNotKept(f'the page did not keep the typed text; the field holds "{" ".join(now.split())[:60]}"')

    def act(self, page, result: dict) -> None:
        """Do the decided action, then wait for the page to settle.
        RESEARCH E41: a click's or a typing's element must be on top at its centre, else it is centred first (a field
        half under another box kept no text: uitp-overlapped); typing is read back (TextNotKept instead of a false
        "done"); a click whose element is gone or that times out reads the page again and clicks the same copy once
        more (result["seen"] = the element list of the decision); what still fails raises the reason Playwright waited
        for as its type (NotVisible / NotEnabled / NotStable / NotAttached / Covered, the text keeps "TimeoutError")."""
        el, op, value = result["element"], result["op"], result["value"]
        loc = locate(page, el)                         # in its frame; wakes a video player (E31)
        failed = None                                  # a click's first try that has failed already (E41)
        if op == "CLICK" and not _present(loc):        # re-rendered since the read: the stamp is gone
            failed = NotAttached(f'the {el.role} "{el.label[:50]}" is no longer on the page (re-rendered or removed, '
                                 "and a fresh read does not say which copy it was)")
        else:
            try:
                loc.scroll_into_view_if_needed(timeout=5000)
            except Exception as e:
                if not _timed_out(e):
                    raise
                if op != "CLICK":
                    why = explain(e, el)
                    if why is e:
                        raise
                    raise why from e
                failed = e                             # (the click's try: hidden, detached, ...)
            if failed is None and op in ("CLICK", "TYPE"):
                _on_top(loc)                           # E41: fill has no hit-target check, the page's handlers do
        # RESEARCH E36: note what the action starts in the page itself - a document request (navigation) and
        # fetch/XHR calls - so the settle below waits for those and for nothing that was already running
        main, navs, commits, calls, asked = page.main_frame, [], [], set(), set()

        def on_request(r):
            try:
                if r.frame != main:
                    return
            except Exception:                          # service-worker requests have no frame
                return
            if r.is_navigation_request():
                navs.append(r)
            elif r.resource_type in ("fetch", "xhr"):
                # E36 review: the same call again within one wait (address without its cache-busting query, same
                # body) is the page polling or reporting progress, not this action: only the first one holds it
                key = (r.method, r.url.split("?")[0], r.post_data_buffer)
                if key not in asked:
                    asked.add(key)
                    calls.add(r)

        def on_end(r):
            calls.discard(r)
        listeners = [("request", on_request), ("requestfinished", on_end), ("requestfailed", on_end),
                     ("framenavigated", lambda f: f == main and commits.append(len(navs)))]
        for event, fn in listeners:
            page.on(event, fn)
        try:
            if op == "CLICK":
                self._click(page, el, loc, result.get("seen"), failed)
            elif op == "TYPE":
                try:
                    loc.fill(value, timeout=5000)
                except Exception as e:
                    why = explain(e, el) if _timed_out(e) else e
                    if why is e:
                        raise
                    raise why from e
                self._check_typed(loc, el, value)      # before Enter: a sent search box may empty itself
                if result.get("press_enter"):          # plan language `search`: type + Enter
                    before = page.url
                    loc.press("Enter", timeout=5000)
                    try:                               # search pages change address, then render
                        page.wait_for_url(lambda u: u != before, timeout=8000)    # lazily (YouTube):
                    except Exception:                  # wait for both (RESEARCH E21)
                        pass
                    page.wait_for_timeout(1500)
            elif op == "SELECT":
                try:
                    loc.select_option(label=value, timeout=5000)
                except Exception:                      # option text differs in case/spacing
                    options = loc.evaluate("s => Array.from(s.options || []).map(o => o.label)")
                    match = next((o for o in options if value.lower() in o.lower()), None)
                    if match is None:
                        raise
                    loc.select_option(label=match, timeout=5000)
            if os.environ.get("DOMPILOT_SETTLE") == "networkidle":     # the wait before E36, for A/B runs
                try:
                    page.wait_for_load_state("networkidle", timeout=3000)
                except Exception:
                    pass                               # some pages never go quiet
                page.wait_for_timeout(300)
            else:
                # E36: settle = the navigation this action started has loaded, then no DOM mutation and no busy
                # spinner on screen for 300 ms, with none of this action's fetch/XHR calls open; at most 3 s.
                # The old wait (networkidle <= 3 s, then 300 ms) waited for silence on every new page.
                # E36 review: the page's own live parts do not count. An element that already changed twice in
                # this wait is a clock (a countdown, a player's time, a carousel, a poller's output); after 1 s no
                # DOM change holds the wait, only a spinner on screen does (many elements changing, animations).
                end = time.monotonic() + 3.0
                while (left := end - time.monotonic()) > 0:
                    nav_open = len(navs) > (commits[-1] if commits else 0) and navs[-1].failure is None
                    if nav_open or calls:
                        page.wait_for_timeout(50)
                        continue
                    seen = len(navs)
                    try:
                        page.wait_for_load_state("load", timeout=max(1, int(left * 1000)))
                        page.evaluate("""([quiet, cap, domCap]) => new Promise((done) => {
                          const busy = () => [...document.querySelectorAll('[aria-busy="true"], .loading, .loader, '
                              + '[class*="spinner"], [role="progressbar"]:not([aria-valuenow])')].some((e) => {
                            // shown on screen, not a number input's arrows. E36 review: a loader faded out (opacity
                            // 0, also on a parent) or 0 high is not shown. aria-hidden says nothing: visible spinners
                            // carry it on purpose (Bootstrap's spinner-border, Font Awesome's fa-spinner)
                            const r = e.getBoundingClientRect(), s = getComputedStyle(e);
                            return !e.matches('input, select, textarea') && r.width > 1 && r.height > 1 && r.bottom > 0
                              && r.top < innerHeight && s.visibility !== 'hidden' && s.opacity !== '0'
                              && (!e.checkVisibility || e.checkVisibility({ opacityProperty: true })); });
                          const t0 = performance.now(), changes = new Map();     // element -> times it changed
                          let t = 0;
                          const finish = () => { obs.disconnect(); clearTimeout(t); clearTimeout(stop); done(); };
                          const arm = () => { clearTimeout(t); t = setTimeout(() => (busy() ? arm() : finish()), quiet); };
                          const obs = new MutationObserver((records) => {
                            let fresh = false;
                            for (const n of new Set(records.map((m) => m.target))) {
                              const k = changes.get(n) || 0;
                              changes.set(n, k + 1);
                              fresh = fresh || k < 2;
                            }
                            if (fresh && performance.now() - t0 < domCap) arm();
                          });
                          obs.observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
                          const stop = setTimeout(finish, cap);
                          arm(); })""", [300, int(left * 1000), 1000])
                    except Exception:                  # a navigation replaced the page meanwhile: look again
                        page.wait_for_timeout(50)
                        continue
                    if len(navs) == seen and not calls:
                        break
        finally:
            for event, fn in listeners:
                page.remove_listener(event, fn)
        role = REPR_ROLE.get(el.role, el.role)
        self.history.append(f"[{role}] {el.label} -> {op}" + (f": {value}" if op != "CLICK" else ""))


def show(step: int, r: dict) -> None:
    if "element" not in r:
        print(f"[{step}] DEFER  {r['reason']}")
        return
    e = r["element"]
    what = f'{r["op"]} {e.role} "{e.label[:50]}"' + (f' value="{r["value"]}"' if r["op"] != "CLICK" else "")
    print(f'[{step}] {r["status"].upper():5}  {r["command"]}')
    print(f'        -> {what}  | confidence {r["confidence"]:.2f} (act if >= {r["threshold"]:.2f}) | '
          f'{r["elements_scored"]}/{r["elements_on_page"]} elements, {r["model_ms"]} ms')
    if r["status"] == "defer":
        print(f'        reason: {r["reason"]}. Top candidates:')
        for el, p in r["top"]:
            print(f'          {p:6.1%}  {el.role} "{el.label[:60]}"')


def main() -> None:
    ap = argparse.ArgumentParser(description="DOMPilot runtime: run step commands on a live page")
    ap.add_argument("url")
    ap.add_argument("commands", nargs="+", help="step commands, in order (what the planner would send)")
    ap.add_argument("--ckpt", default=str(DEFAULT_CKPT))
    ap.add_argument("--target-error", default="0.05", choices=["0.05", "0.1", "0.2"],
                    help="max error rate on the steps it acts on (sets the threshold)")
    ap.add_argument("--show", action="store_true", help="open a visible browser window")
    ap.add_argument("--screenshot", help="save a PNG at the end")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    from playwright.sync_api import sync_playwright

    rt = Runtime(Path(args.ckpt), args.target_error)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.show, args=["--disable-http2"],
                                    slow_mo=300 if args.show else 0)
        page = browser.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
        page.goto(normalize_url(args.url), wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(1000)
        done = 0
        for i, command in enumerate(args.commands, 1):
            r = rt.decide(page, command)
            show(i, r)
            if r["status"] != "act":
                print("        -> handing back to the planner.")
                break
            try:
                rt.act(page, r)
                done += 1
            except Exception as e:
                print(f"        -> action failed: {type(e).__name__}: {str(e)[:120]}")
                break
        print(f"\n{done}/{len(args.commands)} steps done | now at {page.url}")
        if args.screenshot:
            page.screenshot(path=args.screenshot)
            print(f"screenshot: {args.screenshot}")
        browser.close()


if __name__ == "__main__":
    main()
