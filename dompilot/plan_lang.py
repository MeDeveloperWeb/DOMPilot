r"""
Phase 8: the plan language. The LLM writes a short program, this runtime runs it, DOMPilot
does every action. Spec: docs/plan-language.md.

    parse(text)            -> list[Stmt]          (strict grammar, obvious slips corrected - E36; never exec'd)
    Interpreter(...).run() -> result dict         (loops, memory, exceptions -> LLM patch)

The interpreter talks to the browser and to the LLM only through two small interfaces,
so the same code drives Playwright (plan_run.py) and, later, the browser extension:

    env.observe() -> list[Element]   env.url / env.title
                                     (never older than FRESH_S: pages change while the planner thinks)
    env.act(result, press_enter)     env.back()
                                     (act may return {"unsure": why}: shown to the planner before `done`)
    planner.write / patch / report / expand  -> program text

Safety: LLM output is untrusted text. It is parsed by our grammar below; anything else is
an error. Budgets cap actions and LLM calls; irreversible-looking actions need permission.
"""

from __future__ import annotations

import inspect
import json
import re
import time
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import urljoin, urlparse

ROOT = Path(__file__).resolve().parent.parent
SKILLS_FILE = ROOT / "data" / "skills.json"      # remembered `do` expansions, per site
MAX_REPEAT = 20
NEXT_RATIO = 0.25          # "next": candidates scoring >= 25% of the best match
RESULT_MIN_ITEMS = 3       # `open next result`: a result list has >= 3 links to different places
RESULT_MIN_WORDS = 2.0     # ... whose labels average >= 2 words (titles, not menus) - RESEARCH E21. E41
                           # (ws-static-pagination): 3.0 refused webscraper.io's product grid ("HP 350 G1": 2.67),
                           # leaving the footer's social links; menus / categories average 1.3-1.5 words
SETTLE_RETRY_S = 5.0       # E41: an unsure click this soon after an action on the same page ...
SETTLE_RETRY_MS = 1000     # ... waits this long once and decides again (the page was still changing)
CHECKABLE = {"checkbox", "radio"}                       # roles `check` / `uncheck` act on (and any element with a state)
FORM_ROLES = {"checkbox", "radio", "input", "select"}   # E41: an `open` line never targets these (wood-saw)
PUTS = ("type", "select", "search")                     # statements that put a value into the page
# a control that changes a value by one step: never a dropdown trigger, and clicking it sets a value (E41)
STEPPER = re.compile(r"^\s*[-+\u2212\u2013]\s*$|\b(increase|decrease|increment|decrement|plus|minus)\b", re.I)
# words of an error / rejection message (E37, bench F7)
ERRORISH = re.compile(r"\b(invalid|error|expired|incorrect|failed|failure|not valid|not found|not available|try again|"
                      r"minimum|required|wrong|denied|unable|cannot|can't|isn't|already (registered|exists|taken)|"
                      r"you must|must be|please (enter|accept|select|choose|fill|provide|agree))\b", re.I)
# E42: a press was REJECTED only on these words - not "you must" / "please ...", which success pages say too
# ("Thanks for registering! You must verify your email")
REJECTED = re.compile(r"\b(invalid|error|expired|incorrect|failed|failure|not valid|minimum|required|wrong|denied|"
                      r"unable|cannot|can't|already (registered|exists|taken)|try again)\b", re.I)
# E45 (integration finding 8): what a press added to the page says it WORKED - "Booking confirmed! A photo ID is required
# at check-in" is a booking made, not a refusal (a "not successful" / "could not be placed" only keeps the guard: safe).
# Re-review: the common wordings too - "Your booking is complete", "Review submitted. Reviews cannot be edited"
SUCCESS = re.compile(r"\b(confirmed|thank you|thanks|success|successful|successfully|placed|complete|completed|"
                     r"submitted|received|booked|saved|done|all set)\b", re.I)
# E45 (integration finding 5): the browser's reasons (runtime.ActionFailed) for a click it never made - the element was
# hidden, disabled, moving, gone or covered. Any other error may come after the click happened: still a press.
NOT_PRESSED = {"NotVisible", "NotEnabled", "NotStable", "NotAttached", "Covered"}
SENTENCE_END = re.compile(r"[.!?](?=\s|$)")
ERROR_WINDOW = 80          # characters of a long sentence kept on each side of its error word


def error_sentences(text: str) -> list[str]:
    """The error-like sentences of a page's visible text, in page order, each once (E37 F7/F8). E39 (findings 1, 26):
    each LINE is cut at . ! ? around an ERRORISH word (at most ERROR_WINDOW characters each side), so a sentence never
    runs into the next block of the page; one pass of ERRORISH plus slicing - the old [^.!?\\n]{0,80} regex
    backtracked ~80 times per character (1.3 s on a 100k-character page) and ran after newlines were collapsed."""
    out: list[str] = []
    seen: set[str] = set()
    for line in text.splitlines():
        for m in ERRORISH.finditer(line):
            ends = [e.end() for e in SENTENCE_END.finditer(line, max(0, m.start() - ERROR_WINDOW), m.start())]
            lo = ends[-1] if ends else max(0, m.start() - ERROR_WINDOW)
            stop = SENTENCE_END.search(line, m.end(), min(len(line), m.end() + ERROR_WINDOW))
            s = " ".join(line[lo:stop.end() if stop else m.end() + ERROR_WINDOW].split())
            if s and s not in seen:
                seen.add(s)
                out.append(s)
    return out


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def _ekey(text: str) -> str:
    """A sentence (or page text) compared as text: case, spacing and numbers aside - a ticking "Sale ends in 00:299"
    next to "Minimum order 499" is the same sentence a second later (E39, finding 1)."""
    return re.sub(r"\d+", "0", " ".join(text.lower().split()))


def _page_of(url: str) -> str:
    """A page address without an in-page fragment ("#", "#top"); a hash route ("#/cart", "#!/cart") is a page."""
    base, _, frag = (url or "").partition("#")
    return base + ("#" + frag if frag.startswith(("/", "!")) else "")


def _path_of(url: str) -> str:
    """_page_of without the query (E45 re-review): a refused press that redirects to the same page with one
    (cart?error=min, /login?error=1) stayed on that page - the double-press guard keys its spot without the query too.
    A hash route is still a page of its own."""
    base, _, frag = (url or "").partition("#")
    return base.split("?")[0] + ("#" + frag.split("?")[0] if frag.startswith(("/", "!")) else "")


def _modal(el) -> bool:
    """The element is in a dialog that sits ON TOP of the page (aria-modal, alertdialog, a <dialog> opened as modal).
    E39 (findings 2, 15): a cookie banner built as role=dialog leaves the page usable. Element lists without the
    collector's `modal` flag (None / missing) count every dialog, as in E37. The flag comes from the collector fix of
    E39 (collect.js / extractor.Element `modal`, branch fix-G3): without it, findings 2 (non-exact part), 3 (an old
    non-modal banner stays quiet) and 15 are not fixed - only the exact-label rule of _decide protects the page."""
    m = getattr(el, "modal", None)
    return bool(m) if m is not None else bool(getattr(el, "dialog", False))


CHECK_KINDS = ("check", "uncheck", "check_near", "uncheck_near")   # E41: tick / untick (re-review: also `near`)
NEAR_KINDS = ("click_near", "open_near", "check_near", "uncheck_near")
ACTION_KINDS = {"search", "click", "open", "type", "select", "click_next", "open_next", "next_result", "back",
                *CHECK_KINDS, *NEAR_KINDS}   # statements that act on the page (E37 effective-program rule)
CHECKS = ("if_found", "if_text")         # E39 (finding 18): a patch of a check is for this page, not the program
TARGETED = {"click", "open", "click_next", "open_next", *CHECK_KINDS, *NEAR_KINDS}   # arg 0 = a label
FRESH_S = 2.0              # env.observe() reads the page again when its snapshot is older (E31)
DO_MAX_STEPS = 8           # v1.5: DOMPilot runs a `do` sub-goal itself for at most this many actions
RISKY = re.compile(r"\b(buy|pay|purchase|place order|order now|checkout|check out|delete|send|post|"
                   r"publish|transfer|donate|subscribe|unsubscribe|confirm order)\b", re.I)
# buttons that commit something; pressing the same one twice on the same page is stopped
# (RESEARCH E23: a verification loop re-submitted a form 4+ times)
STOP = {"the", "a", "an", "to", "of", "for", "on", "in", "and", "or", "button", "link", "page", "this", "that"}
COMMIT = re.compile(r"\b(submit|save|confirm|apply|send|post|place|order|book|register|sign up|create|update)\b", re.I)
CREATE = re.compile(r"^\s*(create|new\b.*)$", re.I)   # "Create", "New playlist": once per run, any page


# ----------------------------------------------------------------------------- parsing

class PlanError(Exception):
    """The program text is not valid in our grammar."""


# The language as the planner (or an MCP caller) is told it - plan_run.SYSTEM, mcp_server
LANGUAGE = """THE PLAN LANGUAGE (one statement per line; text in double quotes; blocks end with ':' and are indented)
  search "<query>"                    find the site's search box, type the query, press Enter
  click "<what>"   /   open "<what>"  click the element that best matches the description
  click "<what>" near "<anchor>"      when several elements have the same label (e.g. many "Add to cart"),
                                      the copy closest to the anchor (e.g. the product's title)
  type "<text>" into "<field>"
  select "<option>" from "<field>"
  click next "<item>" / open next "<item>"   go through a list: name ONE item of the list exactly as shown
                                      (e.g. the first result's title, or "Add to cart"); each call takes the next
                                      unused item of that same list, in page order. Use it inside repeat.
  open next result                    the next unopened item of the page's main result list (search results,
                                      products, videos) - no name needed, so plan it right after search/open.
                                      Two open next result lines in a row = the next item of the SAME list
  check "<label>"  /  uncheck "<label>"   tick / untick a checkbox, radio or switch - only if it is not already
                                      so (the element list shows (checked) / (unchecked)); never click one.
  check "<label>" near "<anchor>"     the same for one of several identical boxes ("Select row" in each row):
                                      the copy closest to the anchor (the row's name); uncheck ... near too
  do "<sub-goal>"                     a small multi-step goal on a page you have not seen yet (e.g. "save this video to playlist Breakfast")
  if found "<label>":  ...   else:   ...    check whether the page shows that element (use its exact visible label)
  if text "<words>":  ...   else:   ...    check whether the page's text contains these words (a confirmation
                                      message, a result) - use it to verify the outcome, then done
  repeat <N>:                         run the indented block N times (1-20)
  go back                             browser back
  report "<message>"                  stop and show YOU (the planner) the page; you then write the next lines
  ask "<message>"                     stop and tell the USER something only they can do (sign in, solve a
                                      captcha, choose) - the run ends; they will start it again
  done "<message>"                    the task is finished
  pick <number> "<what>"              ONLY when fixing a failed line: act on element number N of the list you were shown
Descriptions work best with the words visible on the page (the element labels). An executor
model runs every line in about 0.1-2 s on a CPU and remembers which elements it already used."""


@dataclass
class Stmt:
    kind: str                      # search click open type select click_next open_next do check uncheck
                                   # click_near open_near check_near uncheck_near
                                   # if_found repeat back report done pick
                                   # (fail: internal only, a `do` expansion's failed check - drop_reports)
    args: list = field(default_factory=list)
    body: list = field(default_factory=list)
    orelse: list = field(default_factory=list)
    line: int = 0
    src: str = ""
    ctx: "Stmt | None" = None      # for `pick` in a patch: the statement it replaces (op + value)
    seen: list | None = None       # for `pick`: the numbered list the planner was shown (E31)


STR =r'"((?:[^"\\]|\\.)*)"'
PATTERNS = [
    ("search", re.compile(rf"^search\s+{STR}$")),
    ("next_result", re.compile(r"^(?:open|click)\s+next\s+result$")),
    ("click_next", re.compile(rf"^click\s+next\s+{STR}$")),
    ("open_next", re.compile(rf"^open\s+next\s+{STR}$")),
    ("click_near", re.compile(rf"^click\s+{STR}\s+near\s+{STR}$")),
    ("open_near", re.compile(rf"^open\s+{STR}\s+near\s+{STR}$")),
    ("check_near", re.compile(rf"^check\s+{STR}\s+near\s+{STR}$")),      # E41 re-review: rows of identical boxes
    ("uncheck_near", re.compile(rf"^uncheck\s+{STR}\s+near\s+{STR}$")),
    ("click", re.compile(rf"^click\s+{STR}$")),
    ("open", re.compile(rf"^open\s+{STR}$")),
    ("check", re.compile(rf"^check\s+{STR}$")),            # E41 (ti-checkboxes): tick only if not ticked yet
    ("uncheck", re.compile(rf"^uncheck\s+{STR}$")),
    ("type", re.compile(rf"^type\s+{STR}\s+into\s+{STR}$")),
    ("select", re.compile(rf"^select\s+{STR}\s+from\s+{STR}$")),
    ("do", re.compile(rf"^do\s+{STR}$")),
    # `if text "A" or text "B":` = any of them (E36: the planner wrote it, and it was a parse retry)
    ("if_found", re.compile(rf"^if\s+found\s+{STR}(?:\s+or\s+(?:found\s+)?{STR})*\s*:$")),
    ("if_text", re.compile(rf"^if\s+text\s+{STR}(?:\s+or\s+(?:text\s+)?{STR})*\s*:$")),
    ("else", re.compile(r"^else\s*:$")),
    ("repeat", re.compile(r"^repeat\s+(\d+)\s*:$")),
    ("back", re.compile(r"^go\s+back$")),
    ("report", re.compile(rf"^report\s+{STR}$")),
    ("done", re.compile(rf"^done\s+{STR}$")),
    ("ask", re.compile(rf"^ask\s+{STR}$")),
    ("pick", re.compile(rf"^pick\s+(\d+)\s+{STR}$")),
]
BLOCKS = {"if_found", "if_text", "else", "repeat"}
ACTIONS = {"search", "click", "open", "type", "select", "click_next", "open_next", "next_result", "back", "pick",
           *CHECK_KINDS, *NEAR_KINDS}                      # statements that change the page


def _unescape(s: str) -> str:
    return s.replace('\\"', '"').replace("\\\\", "\\")


def _strip_comment(line: str) -> str:
    out, quoted, i = [], False, 0
    while i < len(line):
        c = line[i]
        if c == "\\" and quoted and i + 1 < len(line):
            out.append(line[i:i + 2])
            i += 2
            continue
        if c == '"':
            quoted = not quoted
        elif c == "#" and not quoted:
            break
        out.append(c)
        i += 1
    return "".join(out).rstrip()


def _match(text: str, line_no: int) -> Stmt | None:
    for kind, pat in PATTERNS:
        m = pat.match(text)
        if m:
            if kind in ("if_found", "if_text"):
                args = [_unescape(g) for g in re.findall(STR, text)]      # one or more (any of)
            else:
                # numbers only where the grammar has a bare number (repeat N, pick N); quoted text stays
                # text even if it is digits - `click "1"` (a cart badge) crashed before (RESEARCH E19)
                args = [int(g) if (kind in ("repeat", "pick") and k == 0) else _unescape(g)
                        for k, g in enumerate(m.groups())]
            if kind == "repeat" and not 1 <= args[0] <= MAX_REPEAT:
                raise PlanError(f"line {line_no}: repeat must be 1..{MAX_REPEAT}")
            return Stmt(kind, args, line=line_no, src=text)
    return None


def _parse_line(text: str, line_no: int, fixes: list | None = None) -> Stmt:
    st = _match(text, line_no)
    if st is None:
        fixed = _lenient(text)
        st = _match(fixed, line_no) if fixed else None
        if st is None:
            raise PlanError(f"line {line_no}: not a statement of the plan language: {text!r}")
        if fixes is not None:
            fixes.append((line_no, text, fixed))
    return st


# ---- E36: obvious slips are corrected instead of costing a whole LLM re-call (audit: 15 parse retries
# in 103 logged runs). Each rule turns a line into a strict statement; a line still unclear stays an error.
ROLE_WORD = (r"(?:button|link|field|box|text\s*box|search\s*box|input|icon|tab|menu|drop-?down|item|option|"
             r"checkbox|card|row|tile|entry|product|element)")
# E41 (dq-autocomplete/parse): "text input box", "input field", "text input field" - up to 2 of text / input first
ROLE_SUFFIX = rf"(?:(?:text|input)\s+){{0,2}}{ROLE_WORD}"
ROLE_TAIL = rf"(?:\s+(?:text|input)){{0,2}}\s+{ROLE_WORD}"
# no `above`: `near` breaks a tie toward the copy AFTER the anchor (below it), so `above` would pick the
# opposite of what was written - such a line stays an error and the LLM writes it again (review of E36)
QUOTED_NEAR = r"(?:for|next\s+to|beside|below|under|underneath|(?:on|in)(?:\s+the)?)"   # + "Y"
BARE_NEAR = r"(?:next\s+to|beside|below|under|underneath|near)"     # + bare words: "below the password field"
# a quote left in bare words = mixed quote styles (unclear); an apostrophe inside a word (user's) is not one
BARE_QUOTE = re.compile(r"[\"\u201c\u201d\u201e\u2018]|(?<!\w)['\u2019]|['\u2019](?!\w)")
SMART = str.maketrans({"\u201c": '"', "\u201d": '"', "\u201e": '"', "\u2018": "'", "\u2019": "'"})
SINGLE = re.compile(r"(?<![\w'])'((?:[^'\n]|(?<=\w)'(?=\w))*)'(?![\w'])")   # 'It's Only...' keeps its apostrophe
HOLE = re.compile(r"\x01(\d+)\x01")
INLINE = re.compile(rf"^(?P<head>(?:if\s+(?:found|text)\s+{STR}(?:\s+or\s+(?:(?:found|text)\s+)?{STR})*|repeat\s+\d+|"
                    r"else)\s*:)\s*(?P<rest>\S.*)$")


def _fix_quotes(line: str) -> str:
    """Smart and single quotes -> double quotes; only on lines without straight double quotes (mixed = unclear).
    Runs before comments are cut, so a '#' inside 'C#' stays text."""
    if '"' in line:
        return line
    line = line.translate(SMART)
    if '"' in line:
        return line
    return SINGLE.sub(lambda m: q(m.group(1)), line)


def _mask(text: str) -> tuple[str, list[str]] | None:
    """Quoted strings -> \\x01N\\x01, so the rules below never look inside quotes. None if a quote is unpaired."""
    strs: list[str] = []

    def hole(m):
        strs.append(m.group(0))
        return f"\x01{len(strs) - 1}\x01"
    masked = re.sub(STR, hole, text)
    return None if '"' in masked else (masked, strs)


def _bare(words: str) -> str | None:
    """Unquoted anchor / field words -> a label, if they are short and not prose."""
    w = re.sub(rf"{ROLE_TAIL}$", "", re.sub(r"^the\s+", "", words.strip(), flags=re.I), flags=re.I)
    toks = w.split()
    if not 1 <= len(toks) <= 4 or {t.lower() for t in toks} & {"and", "then", "or", "if", "else"}:
        return None
    # `type "tom" into 'Username'`: _fix_quotes skips a line with a straight double quote, so the single
    # quotes reached the label ("'Username'") - no exact-label match, no anchor text found (review of E36)
    return None if BARE_QUOTE.search(w) else w


def _lenient(text: str) -> str | None:
    masked = _mask(text)
    if masked is None:
        return None
    t, strs = masked
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\s*[.;,]+$", "", t)                                    # done "ok".
    t = re.sub(r"^[A-Za-z]+", lambda m: m.group(0).lower(), t)            # Click "Login"
    if re.match(r"(if|repeat|else)\b", t):
        t = t.rstrip(" :") + ":"                                          # if found "x"  (no colon)
        t = re.sub(r"^repeat (\d+) times?:$", r"repeat \1:", t)
        # `if found "Remove" near "Bike Light":` - `if found` has no anchor form; the label alone is checked
        t = re.sub(rf"^(if found \x01\d+\x01) (?:near|{QUOTED_NEAR}) \x01\d+\x01:$", r"\1:", t)
    else:
        t = t.rstrip(" :")                                                # click "Login":
    t = re.sub(r"^(click|open|check|uncheck|tick|untick) (?:on )?(?:the )?(?=\x01)", r"\1 ", t)   # click on the "Login"
    t = re.sub(r"^(un)?tick (?=\x01)", r"\1check ", t)                    # E41: tick "X" = check "X"
    t = re.sub(r" (into|from) the (?=\x01)", r" \1 ", t)                 # into the "Username" field
    t = re.sub(rf"(\x01\d+\x01) {ROLE_SUFFIX}(?= |:|$)", r"\1", t, flags=re.I)   # "Login" button, "X" text input box
    near_verb = r"(click|open|check|uncheck)"                           # E41 re-review: check "X" next to "Y"
    t = re.sub(rf"^{near_verb} (\x01\d+\x01) {QUOTED_NEAR} (\x01\d+\x01)$", r"\1 \2 near \3", t, flags=re.I)
    m = (re.match(rf"^{near_verb} (\x01\d+\x01) {BARE_NEAR} ([^\x01:]+)$", t, re.I)
         or re.match(r"^(type|select) (\x01\d+\x01) (?:into|from) ([^\x01:]+)$", t))
    if m:                                                                 # below the password field
        w = _bare(m.group(3))
        if w is None:
            return None
        strs.append(q(w))
        sep = {"type": "into", "select": "from"}.get(m.group(1), "near")
        t = f"{m.group(1)} {m.group(2)} {sep} \x01{len(strs) - 1}\x01"
    return HOLE.sub(lambda h: strs[int(h.group(1))], t)


def _split_inline(text: str) -> list[tuple[int, str]]:
    """`if text "x": done "a" else: report "b"` on one line (E23) -> the block rows it means (extra indent, text)."""
    m = INLINE.match(text)
    if not m:
        return [(0, text)]
    head, rest = m.group("head"), m.group("rest")
    masked = _mask(rest)
    if masked is None:
        return [(0, text)]
    e = re.search(r"\s+else\s*:\s*", masked[0])
    if e is None:
        return [(0, head), (4, rest)]
    a, b = (HOLE.sub(lambda h: masked[1][int(h.group(1))], s).strip()
            for s in (masked[0][:e.start()], masked[0][e.end():]))
    return [(0, head), (4, a), (0, "else:"), (4, b)] if a and b else [(0, text)]


def parse(text: str, fixes: list | None = None) -> list[Stmt]:
    """fixes: gets (line number, as written, as read) for every corrected line (E36)."""
    rows = []                                           # (indent, line_no, text)
    for n, raw in enumerate(text.replace("\t", "    ").splitlines(), 1):
        line = _fix_quotes(raw)
        body = _strip_comment(line)
        if not body.strip():
            continue
        indent = len(body) - len(body.lstrip(" "))
        parts = _split_inline(body.strip())
        # a quote fixed only inside the comment is not a fix of the statement (parse_fixes is a metric)
        if fixes is not None and (body != _strip_comment(raw) or len(parts) > 1):
            fixes.append((n, raw.strip(), " / ".join(p for _, p in parts)))
        rows += [(indent + extra, n, part) for extra, part in parts]
    stmts, i = _parse_block(rows, 0, rows[0][0] if rows else 0, fixes)
    if i != len(rows):
        raise PlanError(f"line {rows[i][1]}: unexpected indentation")
    return stmts


def _parse_block(rows, i, indent, fixes=None):
    out = []
    while i < len(rows) and rows[i][0] == indent:
        _, n, text = rows[i]
        st = _parse_line(text, n, fixes)
        i += 1
        if st.kind in BLOCKS:
            if i >= len(rows) or rows[i][0] <= indent:
                raise PlanError(f"line {n}: '{text}' needs an indented block under it")
            st.body, i = _parse_block(rows, i, rows[i][0], fixes)
        elif i < len(rows) and indent < rows[i][0] < indent + 4:
            # E36: 1-3 spaces too many under a line that opens no block is a misalignment (e19b: a patch's
            # `done` indented by 3), so that run of lines moves back; a full step (4+) may be a lost header
            base, j = rows[i][0], i
            while j < len(rows) and rows[j][0] >= base:
                rows[j] = (rows[j][0] - (base - indent),) + rows[j][1:]
                j += 1
            if fixes is not None:
                fixes.append((rows[i][1], rows[i][2], "(indentation)"))
        if st.kind == "else":
            if not out or out[-1].kind not in ("if_found", "if_text") or out[-1].orelse:
                raise PlanError(f"line {n}: 'else:' must follow an 'if found' or 'if text' block")
            out[-1].orelse = st.body
            continue
        out.append(st)
    if i < len(rows) and rows[i][0] > indent:
        raise PlanError(f"line {rows[i][1]}: unexpected indentation")
    return out, i


def q(s: str) -> str:
    """A plan-language string literal."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def to_text(stmts: list[Stmt], mark: Stmt | None = None, indent: int = 0) -> str:
    """Program text again. With `mark`, every line gets a 3-character gutter and the marked
    statement an arrow (that is how the LLM sees where a patch is needed)."""
    gut = (lambda st: "-> " if st is mark else "   ") if mark is not None else (lambda st: "")
    lines = []
    for st in stmts:
        lines.append(f"{gut(st)}{' ' * indent}{st.src}")
        if st.body:
            lines.append(to_text(st.body, mark, indent + 4))
        if st.orelse:
            lines.append(f"{gut(None)}{' ' * indent}else:")
            lines.append(to_text(st.orelse, mark, indent + 4))
    return "\n".join(lines)


# ----------------------------------------------------------------------------- running

class Done(Exception):
    pass


class Stop(Exception):
    pass


class AskUser(Exception):
    """`ask "<message>"`: the USER must do something (sign in, solve a captcha, decide)."""


MAX_CALLS_WITHOUT_ACTION = 4   # LLM calls in a row with no action in between -> stuck (Prakash's
                               # YouTube run: 12 silent `report` calls, ~100 s, looked like a hang)


class StepFailed(Exception):
    """DOMPilot was unsure, or the browser refused: becomes an LLM patch."""


class CheckFailed(StepFailed):
    """E39 (re-review of finding 18): an `if found` / `if text` stopped at its own guard (a guessed error message,
    a dialog it did not expect). keep(inner, patch) -> the statement the stored program keeps: the check (`inner`)
    and the patch under a condition that says when it applies - so a replay needs no planner, and a page without
    that message / dialog still runs the check as written."""

    def __init__(self, message: str, keep):
        super().__init__(message)
        self.keep = keep


def _same(a: list, b: list) -> bool:
    """Two statement lists are the same program (kind, args, blocks), however the text was spaced."""
    return len(a) == len(b) and all(x.kind == y.kind and x.args == y.args and _same(x.body, y.body)
                                    and _same(x.orelse, y.orelse) for x, y in zip(a, b))


def _if(kind: str, args: list[str], body: list, orelse: list | None = None) -> "Stmt":
    """A check written by DOMPilot itself (for the stored program)."""
    word = "found" if kind == "if_found" else "text"
    return Stmt(kind, list(args), body=list(body), orelse=list(orelse or []),
                src=f"if {word} " + " or ".join(q(a) for a in args) + ":")


def _targets(stmts: list) -> set[str]:
    """The labels / field names a patch acts on (normalised)."""
    out = set()
    for s in walk(stmts):
        if s.kind in TARGETED and s.args:
            out.add(_norm(str(s.args[0])))
        elif s.kind in ("type", "select") and len(s.args) > 1:
            out.add(_norm(s.args[1]))
        elif s.kind == "pick" and s.seen:
            out.update(_norm(e.label) for e in s.seen if e.index == s.args[0])
    return out


def element_key(el, elements) -> str:
    """Identity for "next" memory: the link address, else label + the label just before it
    (so the 3rd "Add to cart" stays itself even after the 1st turns into "Remove")."""
    if el.href and not el.href.endswith("#"):
        return f"href:{el.href}"
    prev = ""
    for e in elements:
        if e.index == el.index:
            break
        if e.label.lower() != el.label.lower():
            prev = e.label.lower()
    return f"{el.role}|{el.label.lower()}|{prev}"


TEXT_EXCERPT = 1200       # chars of visible page text shown to the LLM (RESEARCH E23)


def _state_note(e) -> str:
    """E41 (pta-table-filter): the collector's state of a control - ' (checked)', ' (unchecked, disabled)' - so the
    planner never "ticks" a box that is ticked already. The label stays as it is (memory keys, Laya inputs)."""
    s = ", ".join(x.strip() for x in (getattr(e, "state", "") or "").split(",") if x.strip())
    return f" ({s})" if s else ""


def _checked(e) -> bool | None:
    """True / False when the collector says the control is checked / unchecked; None when it does not know."""
    states = {x.strip() for x in (getattr(e, "state", "") or "").split(",")}
    return True if "checked" in states else (False if "unchecked" in states else None)


MIXED = "mixed"


def _tick(e) -> bool | str | None:
    """_checked, and MIXED for a tri-state box (E45, integration finding 11: a "Select all" with some rows ticked -
    native indeterminate, aria-checked=mixed): a known state that is neither checked nor unchecked."""
    states = {x.strip() for x in (getattr(e, "state", "") or "").split(",")}
    return MIXED if MIXED in states else _checked(e)


def _tick_name(t) -> str:
    return {True: "checked", False: "unchecked", MIXED: "mixed (partly ticked)"}.get(t, "in an unknown state")


def _checkable(e) -> bool:
    return e.role in CHECKABLE or _tick(e) is not None       # (a toggle button: aria-pressed)


def _not_pressed(e: Exception) -> bool:
    """The browser says the click never happened (runtime.ActionFailed reasons, by name: plan_lang stays a light
    import without the runtime)."""
    return any(c.__name__ in NOT_PRESSED for c in type(e).__mro__)


def _whole(a: str, b: str) -> bool:
    """`a` appears in `b` as whole words (both normalised)."""
    return bool(a) and re.search(rf"(?<!\w){re.escape(a)}(?!\w)", b) is not None


def page_text(env, elements, limit: int = 200) -> str:
    shown = "\n".join(f'[{e.index}] {e.role} "{e.label}"{_state_note(e)}' for e in elements[:limit])
    more = f"\n... {len(elements) - limit} more not shown" if len(elements) > limit else ""
    # E23: with only the element list, the LLM could not see a confirmation message, decided the
    # form was not submitted and submitted it again 4+ times. A short excerpt of the visible text
    # lets it check the outcome itself.
    excerpt = ""
    if hasattr(env, "text"):
        words = " ".join(env.text().split())
        if words:
            excerpt = f"\nVisible text (start): {words[:TEXT_EXCERPT]}" + (" ..." if len(words) > TEXT_EXCERPT else "")
    return f"Page: {env.url} | title: {env.title}{excerpt}\nElements ({len(elements)}):\n{shown}{more}"


class Interpreter:
    def __init__(self, rt, env, planner, goal: str, max_actions: int = 30, max_llm: int = 12,
                 allow_irreversible: bool = False, say=print, skills: dict | None = None, memory=None):
        self.rt, self.env, self.planner, self.goal = rt, env, planner, goal
        # memory.SiteMemory (RESEARCH E33): this site's programs, page map, decisions and skills
        self.memory = memory
        if memory is not None:
            skills = memory.skills
        # only a skills dict this run loaded itself is written back (tests pass {} - that used to wipe the file)
        self._own_skills = skills is None
        self.max_actions, self.max_llm = max_actions, max_llm
        self.allow_irreversible = allow_irreversible
        self.say = say
        self.skills = skills if skills is not None else load_skills()
        self.used: set[str] = set()
        self.committed: set[tuple] = set()             # (page address, button label) already pressed
        self.calls_since_action = 0
        self.log: list[str] = []
        self.program: list[Stmt] = []
        self.replaced: dict[int, tuple] = {}           # id(stmt) -> (stmt, the lines that ran instead)
        self.ran_ok: dict[int, Stmt] = {}              # id(stmt) -> stmt, for lines that ran as written (E37)
        self._text_before: str | None = None           # page text before the last action (E37 done-check)
        self._url_before: str | None = None            # ... and its address (E39: a navigation is not a refusal)
        self._dialog_before: set | None = None         # (role, label) of dialog elements before the last action
        self._done_warned: set[str] = set()            # E39: error sentences already shown, once each (_ekey)
        # re-review of E45: why an action may not have done its job (a pop-under took its click, the page changed
        # anyway) - (action number, why), every one of the run (a later line does not prove it); shown to the planner
        # before `done`, once each
        self._press_doubts: list[tuple] = []
        self._doubt_warned: set[tuple] = set()
        self._guess_warned: set[tuple] = set()         # (check statement, error sentence) already shown
        self._dialog_warned: set[tuple] = set()        # (check statement, dialog elements) already shown
        self._inputs: dict[str, dict] = {}             # page -> {field: value} this run put in (E39: re-arm submit)
        self._rejected: dict[tuple, bool] = {}          # committed spot -> its last press was refused (E42, E45)
        self._refusals: dict[tuple, dict] = {}          # committed spot -> {_ekey: sentence} that refused its last press
        self._after_press: dict[tuple, dict] = {}       # committed spot -> {_ekey: REJECTED sentence} after its press
        self._contested: dict[tuple, int] = {}          # spot -> actions done when its refusal was shown to the planner
        self._stepped: dict[str, int] = {}              # page -> number of its last stepper click ("Increase quantity")
        self._pressed: dict[tuple, tuple] = {}         # committed (page, label) -> (dialog opening or None, the
                                                       # page's inputs) at that press
        self._openings: dict[str, tuple] = {}          # page -> its dialog's last opening (_dialog_opening)
        self._dialog_last: tuple | None = None         # (page, a dialog was open) at the last action
        self._revealed: set[tuple] = set()             # (url, target, anchor) hover reveals tried (E38, E41)
        # E41 (cross/patch-history): what was tried for each failed statement of the program, and which statement a
        # patch line stands in for - the planner is shown both, so it does not write a failed line again
        self._attempts: dict[int, tuple] = {}           # id(original stmt) -> (stmt, [(line, error), ...])
        self._origin: dict[int, tuple] = {}             # id(patch line) -> (patch line, the original stmt)
        self._put: list[tuple] = []                     # (op, typed value / clicked label) of each action (E41)
        self._acted_at: tuple | None = None             # (time, page) of the last action: settle retry (E41)
        self._result_nav: tuple | None = None           # (list page, page it opened) of the last `open next result`
        self._do_depth = 0                              # `do` expansions running now (E41: _done_by_patch)
        self._setup_checks = 0                          # setup-only patches run again so far (E41, _after_setup_patch)
        self.acted: list[tuple] = []                   # (url, command, role, label, nth, how) of each action
        self.examples: list[dict] = []                 # executor training examples (memory.log_training)
        self._pages_seen: set[str] = set()
        self._last = ""                                # kind of the statement that ran last (E36: go back)
        # every corrected line, as written and as read: an MCP caller sees how its program was read (a corrected
        # `if found "X" near "Y":` checks X alone - review of E36)
        self.parse_fixes: list[dict] = []
        self.stats = {"actions": 0, "fast": 0, "slow": 0, "llm_calls": 0, "llm_s": 0.0,
                      "dompilot_ms": 0, "patches": 0, "reports": 0, "expansions": 0, "skill_hits": 0,
                      "memory_hits": 0, "parse_fixes": 0}

    def _parse(self, text: str) -> list[Stmt]:
        fixes: list = []
        stmts = parse(text, fixes)
        for n, before, after in fixes:                    # E36: corrected, not sent back to the LLM
            self.say(f"  [parse] line {n}: read {before!r} as {after!r}")
            self.parse_fixes.append({"line": n, "written": before, "read_as": after})
        self.stats["parse_fixes"] += len({n for n, _, _ in fixes})
        return stmts

    # --- LLM ---------------------------------------------------------------------------
    def _llm(self, kind: str, **kw) -> list[Stmt]:
        if getattr(self.planner, "off", False):           # mcp_server, llm_help=False: the caller wrote
            why = {"patch": lambda: f'line {kw.get("failing")} failed: {kw.get("error")}',   # the program
                   "expand": lambda: f'do "{kw.get("subgoal")}" needs the LLM to expand it',  # and fixes it
                   "report": lambda: f'report "{kw.get("message")}" needs the LLM',
                   "write": lambda: "no program was given"}.get(kind, lambda: kind)()
            raise Stop(f"{why} (LLM help is off)")
        if self.stats["llm_calls"] >= self.max_llm:
            raise Stop(f"LLM call budget ({self.max_llm}) used up")
        if self.calls_since_action >= MAX_CALLS_WITHOUT_ACTION:
            raise Stop(f"stuck: the planner was asked {self.calls_since_action} times in a row without any "
                       "action being possible - try a more specific goal, or do this step yourself")
        for attempt in range(2):                          # one retry if it doesn't parse
            self.stats["llm_calls"] += 1
            self.calls_since_action += 1
            t0 = time.perf_counter()
            text = getattr(self.planner, kind)(goal=self.goal, log=self.log, **kw)
            self.stats["llm_s"] += time.perf_counter() - t0
            self.say(f"  [LLM {kind}] {text.strip()[:300]}")
            try:
                return self._parse(text)
            except PlanError as e:
                if attempt or self.stats["llm_calls"] >= self.max_llm:
                    raise Stop(f"LLM wrote an invalid program twice: {e}")
                kw["error"] = f"{kw.get('error', '')} Your last reply did not parse: {e}".strip()
        return []

    # --- entry point ---------------------------------------------------------------------
    def run(self, program_text: str | None = None) -> dict:
        t_start = time.perf_counter()
        status, message = "stopped", ""
        try:
            if program_text is None:
                els = self.env.observe()
                known = self.memory.context(self.goal) if self.memory is not None else ""
                extra = {"known": known} if known else {}
                self.program = self._llm("write", page=page_text(self.env, els), **extra)
            else:
                try:
                    self.program = self._parse(program_text)
                except PlanError as e:
                    # E39 (finding 22): a recalled program that does not parse (a value with a quote filled in) is a
                    # failed run - stopped, so the memory counts it against that program instead of crashing
                    raise Stop(f"the program does not parse: {e}")
            self.say("program:\n" + to_text(self.program))
            self._block(self.program)
            status, message = "finished", "program ended without done"
        except Done as d:
            status, message = "done", str(d)
        except AskUser as a:
            status, message = "ask", str(a)
        except Stop as s:
            status, message = "stopped", str(s)
        self.stats["seconds"] = round(time.perf_counter() - t_start, 1)
        if self._own_skills:
            save_skills(self.skills)
        return {"status": status, "message": message, "stats": self.stats, "log": self.log,
                "url": self.env.url, "program": self.effective_program(), "parse_fixes": self.parse_fixes}

    # --- what actually ran, for the site memory --------------------------------------------
    def _effective(self, stmts: list[Stmt], depth: int = 0) -> list[Stmt]:
        out = []
        for st in stmts:
            rep = self.replaced.get(id(st))
            if rep is not None and rep[0] is st and depth < 20 and id(st) not in self.ran_ok:
                # (a line that failed in one loop round but worked in others keeps its form: the patch was
                # for that round - E37, bench F3 "Load more")
                out += self._effective(rep[1], depth + 1)   # a patch / report reply / pick that ran instead
            elif st.body or st.orelse:
                out.append(replace(st, body=self._effective(st.body, depth),
                                   orelse=self._effective(st.orelse, depth)))
            else:
                out.append(st)
        return out

    def effective_program(self) -> str:
        """The program with every patch, report reply and pick applied: what to replay next time."""
        return to_text(self._effective(self.program))

    def learn(self, ok: bool, recalled: dict | None = None, verified: bool = False) -> None:
        """After the run: ok = the task was done; verified = a check confirmed it (bench check / MCP expect_text),
        not only the planner's "done" - unverified programs are candidates in the memory (E36). Stores the
        effective program and, from ok runs, the decisions; a failed run counts against the memory decisions it
        used. Every typed value is shown to the memory first, so passwords are scrubbed everywhere."""
        if self.memory is None:
            return
        for url, command, role, label, nth, how in self.acted:
            self.memory.note_typed(command, label)
        self.memory.learn_program(self.goal, self.effective_program(), ok, recalled, verified=verified)
        for url, command, role, label, nth, how in self.acted:
            if how == "dropdown":       # E39 (finding 12): a dropdown's own steps (open, type, option) are no decision
                continue                # for a plain `type ... into <field>` / `click <field>` line
            if ok or how == "memory":
                self.memory.learn_decision(url, command, role, label, nth, ok)
        if ok:                                            # only verified runs become training data
            self.memory.log_training(self.goal, self.examples)
        self.memory.save()

    # --- statements ----------------------------------------------------------------------
    def _block(self, stmts: list[Stmt]) -> None:
        i, skip = 0, set()                                # skip: lines of this block a patch already did (E41)
        while i < len(stmts):
            st = stmts[i]
            if i in skip:
                i += 1
                continue
            keep, failed = None, False
            try:
                extra = self._stmt(st, st.ctx)
                if st.kind in ACTION_KINDS:
                    self.ran_ok[id(st)] = st                  # E37 (bench F3): it worked at least once as written
            except StepFailed as e:
                extra = self._patch(stmts, i, str(e))
                keep = getattr(e, "keep", None)
                failed = True
            if extra:                                     # report/patch lines run next
                # E39 (finding 18): an `if` fails only in its own check (a guessed error message, a dialog), so its
                # patch is what THIS page needed; the stored program never loses the conditional (it used to
                # become the patch: "if found Invalid coupon" -> always type FLAT200). Re-review: the patch is
                # stored inside it, under the condition it was for (a replay used to ask the planner again)
                if st.kind not in CHECKS:
                    self.replaced[id(st)] = (st, extra)   # (keeps st alive: ids are never reused)
                elif keep is not None:
                    self._keep_check(st, keep, extra)
                mark, checks = len(self._put), self._setup_checks
                self._block(extra)
                # (only where the chain of patches ended: an inner patch line's own check already ran the line again;
                # re-review: not when the patch holds a type / select / search line of its own - one its check
                # skipped made the step optional on purpose, `if found "Coupon code": type ...`)
                if (failed and st.kind in PUTS and checks == self._setup_checks
                        and not any(s.kind in PUTS for s in walk(extra)) and not self._value_put(st.args[0], mark)):
                    self._after_setup_patch(stmts, i, st, extra)      # (a setup `do` too: the line is still to do)
                elif failed and self._do_depth:
                    skip |= self._done_by_patch(stmts, i, st, mark)
            i += 1

    def _value_put(self, value: str, mark: int) -> bool:
        """E41 (ti-tinymce-iframe#patch-drops-value): did the actions since `mark` put a value in? Anything typed or
        chosen counts (the planner may have changed the value: another date format), and so does a click on the
        value itself (an option "2", a day "14") or on a stepper ("Increase quantity" x2 for "3")."""
        v = _norm(value)
        for op, what in self._put[mark:]:
            if op in ("TYPE", "SELECT") or (what and (STEPPER.search(what) or _whole(v, what) or _whole(what, v))):
                return True
        return False

    def _done_by_patch(self, stmts: list[Stmt], i: int, st: Stmt, mark: int) -> set[int]:
        """E41 (yt-playback-speed), re-review: line i of a `do` expansion failed and its patch ran. The planner that
        wrote the patch never saw the expansion, so the patch may already have put the value of a LATER line (a
        nested `do "open Tempo and choose 2"`; the expansion's own `select "2" from "Playback speed"` then set the
        speed back). Those later type / select / search lines are skipped - only those, and only for a value put more
        often than the failed line itself needed it ("Confirm email" with the same address still runs). Every other
        line of the expansion still runs, as the planner is told. Returns the indices skipped."""
        done = self._put[mark:]
        used = Counter([_norm(st.args[0])] if st.kind in PUTS else [])
        skip = set()
        for j in range(i + 1, len(stmts)):
            s = stmts[j]
            if s.kind not in PUTS or not _norm(s.args[0]):
                continue
            v = _norm(s.args[0])
            # typed / chosen exactly that, or clicked it (an option "2", a speed "2.0")
            hits = sum(1 for op, what in done if what and (what == v or (op == "CLICK" and _whole(v, what))))
            if hits > used[v]:
                used[v] += 1
                skip.add(j)
                note = f'skipped {s.src}: the patch for {st.src} already put "{s.args[0]}"'
                self.log.append(note)
                self.say(f"  [do] {note}")
        return skip

    def _after_setup_patch(self, stmts: list[Stmt], i: int, st: Stmt, extra: list[Stmt]) -> None:
        """The patch of a failed type / select / search line ran but put no value in: it was a setup step (it clicked
        the editor, opened a menu) and the line itself is still to do - a `done` after it was a false done. The line
        runs once more; if it fails again, the planner is asked once more, told that nothing was typed."""
        self._setup_checks += 1
        verb = "select" if st.kind == "select" else "type"
        note = f'the replacement for {st.src} ran but did not {verb} "{st.args[0]}": running the line again'
        self.log.append(note)
        self.say(f"  [patch] {note}")
        if stmts[i] is not st:
            stmts[i] = st                                 # a setup step is not the line for later loop rounds
        try:
            self._stmt(st, st.ctx)
            self.replaced[id(st)] = (st, list(extra) + [replace(st)])   # stored: the setup, then the line
            return
        except StepFailed as e:
            error = f'{e} (the replacement before it ran but did not {verb} "{st.args[0]}")'
        more = self._patch(stmts, i, error)
        self.replaced[id(st)] = (st, list(extra) + list(more))
        self._block(more)

    def _keep_check(self, st: Stmt, keep, extra: list[Stmt]) -> None:
        """The stored form of a check whose guard fired: the check as stored so far (a copy - the patch may wrap
        it) with the patch under its condition. A patch that only writes the check again ("the message does not
        change this step") adds nothing."""
        patch = [s for s in extra if not _same([s], [st])]
        if not patch:
            return
        prev = self.replaced.get(id(st))
        inner = prev[1][0] if prev is not None and prev[0] is st and len(prev[1]) == 1 else replace(st)
        self.replaced[id(st)] = (st, [keep(inner, patch)])

    def _stmt(self, st: Stmt, ctx: Stmt | None = None) -> list[Stmt] | None:
        k = st.kind
        prev, self._last = self._last, k
        if k == "repeat":
            for _ in range(st.args[0]):
                self._block(st.body)
            return None
        what = " or ".join(f'"{a}"' for a in st.args) if k in ("if_found", "if_text") else ""
        if k == "if_found":
            # E39 (finding 8): a branch that clicks the label needs an element - page text is not clickable
            clicked = {_norm(s.args[0]) for s in walk(st.body) if s.kind in TARGETED and s.args}
            found = any(self._found(a, needs_element=_norm(a) in clicked) for a in st.args)   # any of them (E36)
            self.log.append(f'if found {what} -> {"yes" if found else "no"}')
            if not found:
                self._guessed_error_check(st)
                self._dialog_check(st, what)
            self._block(st.body if found else st.orelse)
            return None
        if k == "if_text":
            # plain text check, no model: does the page show these words? (confirmation
            # messages, results). Replaces "report so I can check" calls - RESEARCH E23
            if not hasattr(self.env, "text"):
                raise StepFailed("this browser cannot read page text")
            norm = lambda x: " ".join(x.lower().split())       # noqa: E731
            page = norm(self.env.text())
            shown = any(norm(a) in page for a in st.args)
            self.log.append(f'if text {what} -> {"yes" if shown else "no"}')
            if not shown:
                self._guessed_error_check(st)
            self._block(st.body if shown else st.orelse)
            return None
        if k == "back":
            try:
                self.env.back()
            except Stop:
                raise
            except Exception as e:
                raise StepFailed(f"could not go back: {type(e).__name__}")
            self.log.append("go back")
            return None
        if k == "done":
            self._doubt_check()
            self._fresh_error_check()
            raise Done(st.args[0])
        if k == "fail":                                   # a `do` expansion's report under its own check
            raise StepFailed(f"the expansion's own check failed: {st.args[0]}")
        if k == "ask":
            raise AskUser(st.args[0])
        if k == "report":
            self.stats["reports"] += 1
            els = self.env.observe()
            return self._llm("report", message=st.args[0], program=to_text(self.program),
                             page=page_text(self.env, els))
        if k == "do":
            return self._do(st.args[0])
        if k == "pick":
            return self._pick(st, ctx)
        if k == "search":
            return self._act(f"type {st.args[0]} into the search box", "TYPE", st.args[0], press_enter=True,
                             want_role="input", field="search")
        if k in NEAR_KINDS:
            return self._near(st)
        if k in ("click", "open"):
            # E41 (wood-saw): `open` goes somewhere - a link or a button, never a filter checkbox or a field
            return self._act(f"{k} {st.args[0]}", "CLICK", "", avoid=FORM_ROLES if k == "open" else ())
        if k in ("check", "uncheck"):
            return self._check(st.args[0], k == "check")
        if k == "type":
            return self._act(f"type {st.args[0]} into {st.args[1]}", "TYPE", st.args[0], want_role="input",
                             field=st.args[1])
        if k == "select":
            if not any(e.role == "select" for e in self.env.observe()):
                return self._select_custom(st.args[0], st.args[1])      # E37 (bench F1)
            try:
                return self._act(f"select {st.args[0]} from {st.args[1]}", "SELECT", st.args[0], want_role="select",
                                 field=st.args[1])
            except StepFailed as e:
                # E37 (bench F10): the decided <select> is another field ("Role" for "Team") or no select at all
                if "but this needs a select" not in str(e) and "does not look like" not in str(e):
                    raise
                return self._select_custom(st.args[0], st.args[1])
        if k in ("click_next", "open_next"):
            return self._next(st)
        if k == "next_result":
            return self._next_result(after_back=prev == "back", after_result=prev == "next_result")
        raise StepFailed(f"cannot run {st.src!r}")

    # --- DOMPilot-backed primitives --------------------------------------------------------
    def _decide(self, command: str, fits=None, avoid=(), prefer=None):
        """fits(result) -> bool: may a pick among a dialog's elements alone be used (the kind of element the line
        needs)? None = any confident pick that carries the command's words. avoid: roles never decided (E41: an
        `open` line). prefer(element) -> bool: decide among those elements only when the page has any (E41 re-review:
        a check line - the checkboxes, not the "Terms of Service" link in the terms box's label). Returns every
        element read (page order for `near` / `next`), not only the ones decided among."""
        els = self.env.observe()
        if not els:
            raise StepFailed("no interactive elements on the page")
        pool = [e for e in els if e.role not in avoid] if avoid else els
        if not pool:
            raise StepFailed(f"nothing on the page can be opened (only {', '.join(sorted(avoid))} elements)")
        if prefer is not None:
            pool = [e for e in pool if prefer(e)] or pool
        if self.memory is not None and self.env.url not in self._pages_seen:
            self._pages_seen.add(self.env.url)
            self.memory.observe_page(self.env.url, [e.label for e in els[:80]])
        if getattr(self.rt, "laya", None) is not None:   # Laya also reads the address, title and page text
            self.rt.page_url, self.rt.page_title = self.env.url, getattr(self.env, "title", "")
            self.rt.page_text = self.env.text() if hasattr(self.env, "text") else ""
        dlg = [e for e in pool if _modal(e)]
        # without the collector's modal flag a dialog may be a cookie banner that leaves the page usable
        unknown = any(getattr(e, "modal", None) is None for e in dlg)
        if dlg and len(dlg) < len(pool) and not (unknown and self._exact_on_page(command, pool, fits)):
            # E37 (bench F9): an open dialog sits on top of the page - its fields first ("Name" is the dialog's
            # "Full name", not the page's "Search by name"); the whole page only if nothing in it fits.
            # E39 (findings 2, 15): only a MODAL dialog (a role=dialog cookie banner leaves the page usable: "Settings"
            # clicked "Cookie settings"), and only a pick of the kind the line needs (a button of a dialog with no
            # fields is no answer to `type ... into "Email"`). A label exactly one page element has wins only when
            # the collector could not say the dialog is modal (re-review: a known modal blocks the page behind it -
            # the page's "Save" / "Email" filter is not the modal's "Save changes" / "Email address", bench F9)
            r = self.rt.decide(None, command, dlg)
            self.stats["dompilot_ms"] += r.get("model_ms", 0)
            if r.get("status") == "act" and not r.get("mismatch") and (fits is None or fits(r)):
                return r, els
        r = self.rt.decide(None, command, pool)
        self.stats["dompilot_ms"] += r.get("model_ms", 0)
        return r, els

    @staticmethod
    def _unsure(r: dict) -> bool:
        return r["status"] != "act" or bool(r.get("mismatch"))

    def _settle_retry(self) -> bool:
        """E41 (yt-playback-speed/no-overlap-after-open): a click that finds nothing within SETTLE_RETRY_S of an action
        on this page may have read a page that was still changing (a menu filling in): wait once, then decide again.
        Only on the failure path; once per action. True = it waited."""
        last, self._acted_at = self._acted_at, None
        if last is None or not hasattr(self.env, "wait"):
            return False
        t, page = last
        if time.monotonic() - t > SETTLE_RETRY_S or _page_of(self.env.url) != page:
            return False
        self.say(f"  [settle] nothing fits right after the last action: waiting {SETTLE_RETRY_MS} ms, reading again")
        self.env.wait(SETTLE_RETRY_MS)
        return True

    def _exact_on_page(self, command: str, els, fits=None) -> bool:
        """Runtime.exact_match on the whole page (E34): exactly one element has the label the command names, and it
        is an element this line can use (a navigating "Team" link is no answer to the dialog's "Team" dropdown)."""
        exact = getattr(self.rt, "exact_match", None)
        if not callable(exact):
            return False
        try:
            hit = exact(command, els)
        except Exception:
            return False
        return hit is not None and (fits is None or bool(fits({"element": hit[1], "op": hit[0], "model": "exact"})))

    def _act(self, command: str, op: str, value: str, press_enter=False, want_role=None, field="", avoid=()):
        el = self._remembered(command, want_role)
        if el is not None and el.role in avoid:
            el = None
        if el is not None:                                # a decision verified on this site before: no model
            self._do_action(el, op, value, press_enter, command, how="memory")
            self.stats["fast"] += 1
            self.stats["memory_hits"] += 1
            return
        def fits(r):                                      # a dialog-only pick must be what this line needs (E39)
            e = r["element"]
            return ((not want_role or e.role == want_role)
                    and (not field or op not in ("TYPE", "SELECT") or r.get("model") == "exact"
                         or field_fits(field, e.label, op, value, getattr(e, "options", None))))
        r, els = self._decide(command, fits, avoid)
        if op == "CLICK" and self._unsure(r) and self._settle_retry():
            r, els = self._decide(command, fits, avoid)   # E41: the page was still changing after the last action
        if self._unsure(r) and self._reveal(field or re.sub(r"^\s*\S+\s+", "", command)):
            r, els = self._decide(command, fits, avoid)   # E38: it was a hover menu - read again after hovering
        el = r["element"]
        if r["status"] != "act":
            raise StepFailed(f'DOMPilot is unsure ({r["reason"]}, confidence {r["confidence"]:.2f})')
        if want_role and el.role != want_role:
            raise StepFailed(f'DOMPilot picked a {el.role} "{el.label}", but this needs a {want_role}')
        # E36 (audit x12): with the field absent, Laya still types into SOME input at ~0.97 (a password into
        # "Search This Site"); runtime's word check covers clicks only. An exact-label pick needs no check.
        if (field and op in ("TYPE", "SELECT") and r.get("model") != "exact"
                and not field_fits(field, el.label, op, value, getattr(el, "options", None))):
            raise StepFailed(f'DOMPilot picked the {el.role} "{el.label[:50]}", which does not look like "{field}" '
                             "(no shared word) - that field may not be on this page")
        self._do_action(el, op, value, press_enter, command, how=f"DOMPilot {r['confidence']:.2f}")
        self.stats["fast"] += 1

    def _check(self, label: str, want: bool):
        """E41 (ti-checkboxes, pta-table-filter): `check "<label>"` ticks a checkbox / radio / switch only if it is not
        ticked yet, `uncheck` the opposite - `click` toggles, so "tick both" unticked the box that started ticked, and
        a replay from memory depended on the start state. The state is the collector's (Element.state); without one
        the control is clicked as `click` would. After the click the state is read again: a click that did not
        change it (a label that is not the control) is a failed line, not a silent wrong state."""
        verb = "check" if want else "uncheck"
        command = f"{verb} {label}"
        el, how = self._remembered(command), "memory"
        if el is not None and not _checkable(el):
            el = None
        if el is None:
            fits = lambda r: _checkable(r["element"])     # noqa: E731
            # (a click on it: exact labels and Laya's verbs; among the page's checkable elements, if it has any)
            r, _ = self._decide(f"click {label}", fits, prefer=_checkable)
            if self._unsure(r) and self._settle_retry():
                r, _ = self._decide(f"click {label}", fits, prefer=_checkable)
            if self._unsure(r) and self._reveal(label):
                r, _ = self._decide(f"click {label}", fits, prefer=_checkable)
            if r["status"] != "act":
                raise StepFailed(f'DOMPilot is unsure ({r["reason"]}, confidence {r["confidence"]:.2f})')
            el, how = r["element"], f"DOMPilot {r['confidence']:.2f}"
            if not _checkable(el):
                raise StepFailed(f'DOMPilot picked the {el.role} "{el.label[:50]}", which is not a checkbox, radio or '
                                 "switch")
        self._toggle_to(el, want, command, how)
        self.stats["fast"] += 1
        if how == "memory":
            self.stats["memory_hits"] += 1

    def _toggle_to(self, el, want: bool, command: str, how: str, words: str | None = None) -> None:
        """Click a checkable element only if its state is not `want` yet, and check the state after the click.
        E45 (integration findings 11, 12): a tri-state box (MIXED: "Select all" with some rows ticked) is a known state
        too - a click turns it to one side (Chrome: checked), so `uncheck "Select all"` ticked every row and said done;
        the state is read back and, from mixed, the box is clicked once more when the click went the other way. A click
        that took the browser to another page where the box is not (a link inside the box's label) fails the line.
        words: what the irreversible-action check reads instead of the command (_do_action)."""
        now = _tick(el)
        state = "checked" if want else "unchecked"
        if now is want:
            self.log.append(f"{command} -> already {state}")
            self.say(f'  {el.role} "{el.label[:50]}" is already {state}')
            self.calls_since_action = 0                   # the step is done: no action was needed
            return
        if not want and el.role == "radio":
            raise StepFailed(f'"{el.label[:50]}" is a radio button: clicking it cannot untick it - check another '
                             "option of its group")
        same = [e.index for e in self.env.observe() if e.role == el.role and e.label == el.label]
        nth = same.index(el.index) if el.index in same else 0
        page = _page_of(self.env.url)
        self._do_action(el, "CLICK", "", False, command, how=how, check_line=True, words=words)
        if now is None:
            return                                        # no state known before: nothing to compare with
        after, again = self._tick_after(el, nth, page, state)
        if after is not want and now == MIXED and after in (True, False) and again is not None:
            # (a tri-state box: mixed -> checked on the first click, the second one unticks it; a Gmail-style box
            # clears the rows first, then the second click ticks them all)
            self.say(f'  {el.role} "{el.label[:50]}" went from mixed to {_tick_name(after)}: clicking it once more')
            self._do_action(again, "CLICK", "", False, command, how=how, check_line=True, words=words)
            after, _ = self._tick_after(el, nth, page, state)
        if after is not None and after is not want:
            raise StepFailed(f'clicked {el.role} "{el.label[:50]}", but it is {"still " if after == now else ""}'
                             f"{_tick_name(after)}, not {state}")

    def _tick_after(self, el, nth: int, page: str, state: str):
        """(the state of the clicked box read again, that box) after a click; (None, None) when it cannot be read - it
        left this page (same page: it may have closed with its menu, as before). StepFailed when the click took the
        browser to another page where that box is not: the box was not ticked there (E45, finding 12)."""
        same = [e for e in self.env.observe() if e.role == el.role and e.label == el.label]
        if nth < len(same):
            return _tick(same[nth]), same[nth]
        if _page_of(self.env.url) != page:
            raise StepFailed(f'clicking {el.role} "{el.label[:50]}" opened another page ({self.env.url[:80]}) instead '
                             f"of making it {state} - a link inside its label, maybe; go back if the form is still needed")
        return None, None

    def _new_errors(self, same_page: bool = False, limit: int = 10) -> list[str]:
        """Error-like sentences on the page now that were not on it before the last action (E37). A sentence is old
        when the text before had it, numbers aside (E39: a ticking counter next to "Minimum order 499" made a "new"
        window on every read). same_page (E39, finding 1): none after a navigation - every sentence of a new page is
        new, and its static help text ("If the information is wrong you should see error messages") is no refusal."""
        if self._text_before is None or not hasattr(self.env, "text"):
            return []
        if same_page and _page_of(self.env.url) != _page_of(self._url_before or ""):
            return []
        try:
            now = self.env.text()
        except Exception:
            return []
        before = _ekey(self._text_before)
        known = {_ekey(s) for s in error_sentences(self._text_before)}
        out = []
        for s in error_sentences(now):
            k = _ekey(s)
            if k not in known and k not in before:       # (the set first: most sentences of a page are old)
                out.append(s)
                if len(out) >= limit:
                    break
        return out

    def _fresh_errors(self) -> list[str]:
        """For a patch: the step may have failed because the page refused the action before it (a form error)."""
        return self._new_errors()[:3]

    def _refusal_shown(self, sentences) -> None:
        """E45 re-review (integration finding 8, b2): these sentences are shown to the planner as the result of the last
        action. A press "refused" by one of them is no longer a refusal by itself: the success text may just say
        "required" or "cannot" ("Your reservation is made. A photo ID is required at check-in"), and a planner sent back
        by the done check pressed Book now a second time. The same press again is stopped (E23) unless the planner
        changed something first - new input (E39), or a stepper on that page (F14: raise the quantity, apply again)."""
        keys = {_ekey(s) for s in sentences}
        for spot, refused in self._rejected.items():
            if refused and keys & set(self._refusals.get(spot, {})):
                self._rejected[spot] = False
                self._contested[spot] = self.stats["actions"]

    def _fresh_error_check(self) -> None:
        """E37 (bench F8): the program says done, but the last action made the page show an error ("You must accept
        the Terms of Service to continue") - the planner sees it first, once per message, so it cannot loop. E39
        (finding 1): only sentences new on the SAME page; with LLM help off the run finishes (the log keeps the
        message) - stopping refused correct runs."""
        fresh = [h for h in self._new_errors(same_page=True) if _ekey(h) not in self._done_warned][:3]
        if not fresh:
            return
        self._done_warned.update(_ekey(h) for h in fresh)
        shown = " | ".join(f'"{h[:120]}"' for h in fresh)
        if getattr(self.planner, "off", False):
            self._note(f"finished, but after the last action the page shows: {shown}")
            return
        self._refusal_shown(fresh)
        raise StepFailed(f"about to finish, but after the last action the page shows: {shown} "
                         "(if the task is done anyway, write the done line again)")

    def _doubt_check(self) -> None:
        """Re-review of E45 (finding 9): the program says done, but the env said an action may not have done its job
        - a pop-under took its click, and the page changed anyway, so it was not pressed again. Not a plain success,
        also when more lines ran after it ("Add to cart", then "View cart"): the planner sees each once (it writes
        done again, or what is missing); with LLM help off the run finishes and the log keeps it."""
        fresh = [d for d in self._press_doubts if d not in self._doubt_warned]
        if not fresh:
            return
        self._doubt_warned.update(fresh)
        why = "; ".join(d[1] for d in fresh[:3])
        if getattr(self.planner, "off", False):
            self._note(f"finished, but {why}")
            return
        raise StepFailed(f"about to finish, but {why} (if the task is done anyway, write the done line again)")

    def _guessed_error_check(self, st: Stmt) -> None:
        """E37 (bench F7): `if found "Invalid coupon"` is the planner's GUESS at an error message; when it is "no" but
        the page does show an error-like sentence ("This coupon has expired"), the branch must not be skipped
        silently - the planner is shown the real message and decides. E39 (finding 1): only a sentence that is new
        since the last action (a footer's "Can't find your order?" is not the coupon's answer), once per statement
        and message (a planner that keeps its check was asked until "stuck"); with LLM help off the branch the
        check chose runs (the log keeps the message)."""
        args = st.args
        if not any(ERRORISH.search(a) for a in args) or not hasattr(self.env, "text"):
            return
        hits = [h for h in self._new_errors() if not any(a.lower() in h.lower() for a in args)]
        hits = [h for h in hits if (st.src, _ekey(h)) not in self._guess_warned][:3]
        if not hits:
            return
        self._guess_warned.update((st.src, _ekey(h)) for h in hits)
        shown = " | ".join(f'"{h[:120]}"' for h in hits)
        asked = " or ".join(f'"{a}"' for a in args)
        if getattr(self.planner, "off", False):
            self._note(f"checked for {asked}, which is not on the page, but the page says: {shown}")
            return
        # stored: `if text "<the real message>": <patch>` with the check as written in its else - a replay that
        # shows the message needs no planner; one that does not (the coupon worked) runs the check as before
        said = [h[:120].rstrip() for h in hits]
        self._refusal_shown(hits)
        raise CheckFailed(f"checked for {asked}, which is not on the page, but the page says: {shown} "
                          "(if that message does not change this step, write the line again)",
                          keep=lambda inner, patch: _if("if_text", said, patch, [inner]))

    def _dialog_check(self, st: Stmt, what: str) -> None:
        """E37 (bench F6): a guessed `if found "Confirm"` must not skip a confirm dialog silently when the dialog's
        button is named otherwise ("Delete user") - the planner is shown the dialog. E39 (finding 3): only for that
        shape - an `if found` with no else (an else says what to do when it is absent), a dialog that appeared with
        the last action or is modal (a cookie banner that was already there is not this step's dialog), once per
        statement and dialog; with LLM help off the line is skipped as before E37 (the log says why)."""
        if st.orelse:
            return
        before = self._dialog_before
        dlg = [e for e in self.env.observe() if getattr(e, "dialog", False)
               and (_modal(e) or (before is not None and (e.role, e.label) not in before))]
        if not dlg:
            return
        key = (st.src, tuple(sorted((e.role, e.label) for e in dlg)))
        if key in self._dialog_warned:
            return
        self._dialog_warned.add(key)
        shown = ", ".join(f'"{e.label[:40]}"' for e in dlg[:10])
        if getattr(self.planner, "off", False):
            self._note(f"{what} is not on the page, but a dialog is open with: {shown}")
            return
        labels = list(dict.fromkeys(e.label for e in dlg if e.label.strip()))

        def keep(inner, patch):
            # stored: the check's else (it had none) = `if found "<that dialog's label>": <patch>` - the label the
            # patch acts on, else the dialog's first labels; a replay without that dialog skips it (a cookie
            # banner's `click "Allow all"` must not fail every page without the banner)
            acts = _targets(patch)
            use = ([lb for lb in labels if _norm(lb) in acts] or labels)[:3]
            if not use:
                return inner                              # (a dialog of unlabelled elements: nothing to check for)
            guard = _if("if_found", use, patch)
            if not inner.orelse and inner.kind == "if_found":
                return replace(inner, orelse=[guard])
            return replace(guard, orelse=[inner])      # (a check stored with an else already: the guard first)
        raise CheckFailed(f"{what} is not on the page, but a dialog is open with: {shown} (if this step needs the "
                          "dialog, write the line for it; if not, write the line again)", keep=keep)

    def _note(self, text: str) -> None:
        """With LLM help off a check that would have asked the planner only says so: in the log, and as a "!" line,
        which mcp_server returns to the caller as a problem (re-review: the log is not in its result)."""
        self.log.append(f"note: {text}")
        self.say(f"  ! note: {text}")

    @staticmethod
    def _trigger_problem(r: dict, field: str, value: str) -> str:
        """Why the element decided for `click <field>` cannot be that dropdown's trigger ("" = it can be). E39: the
        trigger is clicked and may be typed into, so it must look like the field (finding 12: "City name" opened and
        overwrote "Full name" - the same check as a `type` line) and must not be a button that commits or creates
        (finding 13: "Confirm delivery slot" was pressed to "open" the slot dropdown) unless the field itself is
        named with that word ("Sort order"); a link that goes somewhere is no dropdown either. Re-review: the commit
        rule is for buttons and links only - a combobox (collected as an input) submits nothing when clicked, and
        its label shows its current value ("Sort by: Order date", "New York")."""
        el = r["element"]
        if el.role not in ("input", "button", "link") or (el.role == "link" and el.href and not el.href.endswith("#")):
            return f'DOMPilot picked the {el.role} "{el.label[:40]}" for the dropdown "{field}", which does not open a list'
        if el.role != "input" and STEPPER.search(el.label) and not STEPPER.search(field):
            # E41 (yt-playback-speed): "Increase playback speed 0.05" was clicked to "open" the speed list
            return (f'the best match for the dropdown "{field}" is "{el.label[:40]}", a stepper (it changes the value '
                    "by one step), not a list")
        commits = {w.lower() for w in COMMIT.findall(el.label)} - {w.lower() for w in COMMIT.findall(field)}
        if el.role != "input" and (commits or (CREATE.search(el.label) and not CREATE.search(field))):
            return (f'the best match for the dropdown "{field}" is "{el.label[:40]}", which would submit or create, '
                    "not open a list")
        if r.get("model") != "exact" and not field_fits(field, el.label, "SELECT", value):
            return (f'DOMPilot picked the {el.role} "{el.label[:40]}", which does not look like the dropdown "{field}" '
                    "- that field may not be on this page")
        return ""

    def _select_custom(self, value: str, field: str):
        """E37 (bench F1): a dropdown that is not a <select> - a combobox trigger + a list of role=option items, as
        component libraries render them, or an autocomplete input. Open it (or type the value), read the page
        again, click the option with that label among the elements that just appeared. E39 (findings 6, 14): only
        those (the whole page gave "Blue" links and "Upgrade to Premium" buttons), and only the exact label or the
        value as whole words of one ("UK" is not "Ukraine")."""
        norm = lambda s: " ".join(s.lower().split()).strip(" :▾▼")    # noqa: E731
        r, els = self._decide(f"click {field}", fits=lambda r: not self._trigger_problem(r, field, value))
        trig = r["element"]
        if r["status"] != "act":
            raise StepFailed(f'cannot find the dropdown "{field}" ({r.get("reason", "")})')
        problem = self._trigger_problem(r, field, value)
        if problem:
            raise StepFailed(problem)
        before = Counter((e.role, norm(e.label)) for e in els)
        v = norm(value)
        word = re.compile(rf"(?<!\w){re.escape(v)}(?!\w)")

        def option():
            now = [e for e in self.env.observe() if norm(e.label) != norm(trig.label)]
            have = Counter((e.role, norm(e.label)) for e in now)
            new = [e for e in now if have[(e.role, norm(e.label))] > before[(e.role, norm(e.label))]]
            exact = [e for e in new if norm(e.label) == v]
            starts = [e for e in new if word.match(norm(e.label))] if len(v) >= 3 else []
            inside = [e for e in new if word.search(norm(e.label))] if len(v) >= 3 else []
            pick = exact[:1] or (starts if len(starts) == 1 else []) or (inside if len(inside) == 1 else [])
            if pick:
                return pick[0], None
            return None, ", ".join(f'"{e.label[:30]}"' for e in new[:12]) or "nothing new appeared"

        # open it first (a div combobox is collected as an input too, and clicking a real input only focuses it);
        # an autocomplete shows its options only after typing
        self._do_action(trig, "CLICK", "", False, f"click {field}", how="dropdown: open")
        self.stats["fast"] += 1
        if hasattr(self.env, "wait"):
            self.env.wait(250)
        opt, shown = option()
        if opt is None and trig.role == "input":
            self._do_action(trig, "TYPE", value, False, f"type {value} into {field}", how="dropdown: type")
            self.stats["fast"] += 1
            if hasattr(self.env, "wait"):
                self.env.wait(400)
            opt, shown = option()
        if opt is None and hasattr(self.env, "wait"):
            self.env.wait(600)                            # E39 (finding 14): a list that renders late - read again
            opt, shown = option()
        if opt is None:
            raise StepFailed(f'opened "{trig.label[:40]}" but no option "{value}" appeared (new on the page: {shown})')
        self._do_action(opt, "CLICK", "", False, f"select {value} from {field}", how="dropdown: option",
                        field_key=field)
        self.stats["fast"] += 1
        return None

    def _reveal(self, target: str, near: str = "") -> bool:
        """Ask the browser to show a hover-only element named `target` (once per target, anchor and page). E41
        (ti-hovers): `near` = the anchor of a `click X near Y` line, for an env that can hover the card that holds Y
        (3 identical hidden "View profile" links); an env without that argument hovers by label alone."""
        if not hasattr(self.env, "reveal") or not target.strip():
            return False
        near = near.strip() if near.strip() and self._reveal_takes_near() else ""
        key = (self.env.url, target.strip().lower(), near.lower())
        if key in self._revealed:
            return False
        self._revealed.add(key)
        if near:
            return bool(self.env.reveal(target.strip(), near=near))
        return bool(self.env.reveal(target.strip()))

    def _reveal_takes_near(self) -> bool:
        if not hasattr(self.env, "reveal"):
            return False
        try:
            params = inspect.signature(self.env.reveal).parameters.values()
        except (TypeError, ValueError):
            return False
        return any(p.name == "near" or p.kind is inspect.Parameter.VAR_KEYWORD for p in params)

    def _remembered(self, command: str, want_role=None):
        if self.memory is None:
            return None
        d = self.memory.decision(self.env.url, command)
        if d is None:
            return None
        same = [e for e in self.env.observe() if e.role == d["role"] and e.label == d["label"]]
        if len(same) > 1 and not (all(e.href for e in same) and len({e.href for e in same}) == 1):
            # E45 (integration finding 10): identical copies (rows of "Select row" boxes) - which one a line means is
            # not in its words, and the nth of an earlier run is that run's row: never from memory (the runtime
            # defers on such copies too, E30; a `near` line says which). Copies that go to one place are one choice.
            return None
        el = same[d["nth"]] if d["nth"] < len(same) else None
        return None if el is None or (want_role and el.role != want_role) else el

    def _next(self, st: Stmt):
        verb = "click" if st.kind == "click_next" else "open"
        avoid = FORM_ROLES if verb == "open" else ()

        def read():
            r, els = self._decide(f"{verb} {st.args[0]}", avoid=avoid)
            ranking = r["ranking"]
            top = ranking[0][0]
            if r.get("top_logit", 99.0) < getattr(self.rt, "act_logit", -99.0) or r.get("mismatch"):  # E16 / E28
                return r, els, 0.0, f'nothing on the page matches "{st.args[0]}" well (score {r["top_logit"]:.1f})'
            # 1. DOMPilot must be sure which element is meant (the top match plus its exact duplicates,
            #    so 6 identical "Add to cart" buttons count as one confident match)
            mass = sum(p for e, p in ranking if e.role == top.role and e.label.lower() == top.label.lower())
            conf = self.rt.calibrated(min(1.0, mass) * r["p_op"])
            if conf < self.rt.tau:
                return r, els, conf, (f'DOMPilot is unsure which element "{st.args[0]}" means (confidence {conf:.2f}); '
                                      "name one item of the list exactly as shown")
            return r, els, conf, ""
        r, els, conf, problem = read()
        if problem and self._reveal(st.args[0]):          # E41 (ti-hovers): a hover-only list, as for `click`
            r, els, conf, problem = read()
        if problem:
            raise StepFailed(problem)
        ranking = r["ranking"]
        top = ranking[0][0]
        order = {e.index: i for i, e in enumerate(els)}
        if top.path:
            # 2. "next" = items of the same list as that element (same place in the page structure),
            #    in page order. Links: any title in the list. Buttons: same label only, so a clicked
            #    "Add to cart" that turned into "Remove" is not clicked again.
            group = [e for e in els if e.path == top.path and e.role == top.role
                     and (bool(e.href) if top.href else e.label.lower() == top.label.lower())]
            group.sort(key=lambda e: order.get(e.index, 0))
        else:                                             # no structure info: score order
            group = [e for e, p in ranking if p >= NEXT_RATIO * ranking[0][1]]
            group.sort(key=lambda e: order.get(e.index, 0))
        for el in group:
            key = element_key(el, els)
            if key not in self.used:
                self.used.add(key)
                self._do_action(el, "CLICK", "", False, f"{verb} next {st.args[0]}", how=f"DOMPilot next {conf:.2f}")
                self.stats["fast"] += 1
                return None
        if verb == "click" and len(group) == 1 and not group[0].href and group[0].role == "button":
            # E47 (16-task regression, task 13): `repeat 5: click next "Add Element"` on a page with ONE such button
            # means "press it again" - there is no list to walk. Links (`open next`) stay one-time.
            self._do_action(group[0], "CLICK", "", False, f"{verb} next {st.args[0]}", how=f"DOMPilot again {conf:.2f}")
            self.stats["fast"] += 1
            return None
        raise StepFailed(f'every element matching "{st.args[0]}" was already used in this run')

    def _next_result(self, after_back: bool = False, after_result: bool = False):
        """`open next result`: the page's main result list = the group of links that share one
        place in the page structure (Element.path), point to >= 3 different addresses and have
        title-like labels; score = items x average words (books: titles beat the 50 one-word
        categories; YouTube/HN: video/story titles win). Walk it in page order, skipping links
        already opened in this run. No model call - plain page structure."""
        nav, self._result_nav = self._result_nav, None
        if after_result and nav is not None and nav[0] != nav[1] and _page_of(self.env.url) == nav[1]:
            # E41 (books-deep-page): `open next result` right after one that opened a page = the next item of the
            # SAME list ("the second book" was two of them with no go back: it opened the first book's "you might
            # like" item). Back to the page that list was read on first.
            self.say("  [result] open next result twice in a row: going back to the result list first")
            self.log.append("go back (to the result list: open next result twice in a row)")
            try:
                self.env.back()
            except Stop:
                raise
            except Exception as e:
                raise StepFailed(f"could not go back to the result list: {type(e).__name__}")
            after_back = True
        best, els = self._result_list()
        if best is None and after_back and hasattr(self.env, "reload"):
            # E36 (audit: YouTube task 16, x6): after `go back` a single-page app may show the results address
            # without rendering the list again; patches only repeated this line. Load the page again, once.
            self.say("  [recover] no result list after go back: loading the page again")
            self.log.append("reload (no result list after go back)")
            try:
                self.env.reload()
            except Stop:
                raise
            except Exception as e:
                raise StepFailed(f"no result list after go back, and the page did not load again: {type(e).__name__}")
            best, els = self._result_list()
        if best is None:
            raise StepFailed("no result list found on this page (no group of >= 3 title-like links)")
        for el in sorted(best, key=lambda e: e.index):
            key = element_key(el, els)
            if key not in self.used:
                self.used.add(key)
                list_page = _page_of(self.env.url)
                self._do_action(el, "CLICK", "", False, "open next result", how=f"result list ({len(best)} items)")
                self.stats["fast"] += 1
                self._result_nav = (list_page, _page_of(self.env.url))
                return None
        raise StepFailed("every item of the result list was already opened in this run")

    def _result_list(self):
        """(the page's main result list or None, the elements read)."""
        for attempt in range(3):                          # lists often render late (YouTube): look again
            els = self.env.observe()
            here = _page_of(self.env.url)
            groups: dict[str, list] = {}
            for e in els:
                if e.role == "link" and e.href and e.path:
                    groups.setdefault(e.path, []).append(e)
            scored, chrome = [], []
            for g in groups.values():
                hrefs = {e.href for e in g}
                words = sum(len(e.label.split()) for e in g) / len(g)
                if len(hrefs) < RESULT_MIN_ITEMS or words < RESULT_MIN_WORDS:
                    continue
                if all(_page_of(urljoin(self.env.url, h)) == here for h in hrefs):
                    continue                              # E41: in-page links (a table of contents) are no results
                # E41 (ws-static-pagination): a list in the page's header / nav / footer (the footer's 3 social links)
                # is no result list while the page has another
                (chrome if all(getattr(e, "chrome", False) for e in g) else scored).append(
                    (len(hrefs) * words, min(e.index for e in g), g))
            scored = scored or chrome
            best = None
            if scored:
                # RESEARCH E25/H26: the main list is the one that starts EARLIEST among the strong
                # candidates (>= 30% of the best score) - YouTube's regular results come before the
                # Shorts shelf, which has more items and used to win on count alone
                top_score = max(s for s, _, _ in scored)
                best = min((x for x in scored if x[0] >= 0.3 * top_score), key=lambda x: x[1])[2]
            if best is not None or not hasattr(self.env, "wait"):
                break
            self.env.wait(1500)
        return best, els

    def _near(self, st: Stmt):
        """click "<what>" near "<anchor>": for identical elements (6 x "Add to cart"), take the
        copy that belongs with the anchor (product title, table row label, ...) - _copy_of (E45: the page's rows /
        cards and the list's structure decide; page order only for a click neither can place).
        DOMPilot must be sure what <what> is (top match + its exact duplicates) and must find
        the anchor; the choice between the copies is then plain page structure, no guessing.
        check / uncheck "<what>" near "<anchor>" (E41 re-review): the same choice among the page's checkable
        elements, then ticked / unticked only if it is not so yet (rows of identical "Select row" boxes)."""
        verb = st.kind.split("_")[0]                      # click / open / check / uncheck
        what, anchor = st.args
        avoid = FORM_ROLES if verb == "open" else ()
        boxes = verb in ("check", "uncheck")
        prefer = _checkable if boxes else None
        fits = (lambda r: _checkable(r["element"])) if boxes else None      # noqa: E731
        # E41 (ti-hovers), re-review: copies shown only on hover (3 x "View profile", one per user card) are revealed
        # only by an env that hovers the ANCHOR's card. One that hovers by label alone shows the first card's copy -
        # then the only copy, and it was clicked as "near" any anchor (user 1's profile for "name: user2")
        hover = self._reveal_takes_near()

        def read():
            r, els = self._decide(f"{'open' if verb == 'open' else 'click'} {what}", fits, avoid, prefer)
            ranking = r["ranking"]
            top = ranking[0][0]
            group = [e for e, p in ranking if e.role == top.role and e.label.lower() == top.label.lower()]
            mass = sum(p for e, p in ranking if e in group)
            conf = self.rt.calibrated(min(1.0, mass) * r["p_op"])
            weak = (conf < self.rt.tau or r.get("top_logit", 99.0) < getattr(self.rt, "act_logit", -99.0)
                    or bool(r.get("mismatch")))
            return els, group, conf, (f'DOMPilot is unsure which element "{what}" means (confidence {conf:.2f})'
                                      if weak else "")

        els, group, conf, problem = read()
        if problem and hover and self._reveal(what, near=anchor):
            els, group, conf, problem = read()            # the copies showed only on hover: read again
        if problem:
            raise StepFailed(problem)
        el, how, score = self._near_copy(anchor, els, group, conf, boxes)
        if el is None and hover and self._reveal(what, near=anchor):
            # the copy shown is another card's (a hover left by an earlier step) and the anchor is not shown: hover the
            # anchor's card, read again
            els, group, conf, problem = read()
            if problem:
                raise StepFailed(problem)
            el, how, score = self._near_copy(anchor, els, group, conf, boxes)
        if el is None:
            # (E45 re-review: the env turned the shown copy down - the anchor's own row hides one - and hovering that
            # row did not show it: the anchor is on the page, say what is wrong)
            why = str(getattr(self.env, "near_note", "") or "")
            raise StepFailed(why or f'cannot find "{anchor}" on the page (score {score:.1f})')
        command = f"{verb} {what} near {anchor}"
        if boxes:
            if not _checkable(el):
                raise StepFailed(f'DOMPilot picked the {el.role} "{el.label[:50]}", which is not a checkbox, radio or '
                                 "switch")
            self._toggle_to(el, verb == "check", command, how)
        else:
            self._do_action(el, "CLICK", "", False, command, how=how)
        self.stats["fast"] += 1

    def _near_copy(self, anchor: str, els, group, conf: float, boxes: bool = False):
        """(the copy of `group` next to the anchor or None, how it was chosen, the anchor's score). boxes: a check /
        uncheck line - StepFailed when the page cannot say which of the two copies around the anchor is its own."""
        ra, _ = self._decide(f"click {anchor}")
        a, score = ra["ranking"][0][0], ra.get("top_logit", 0.0)
        if ra.get("top_logit", 99.0) < getattr(self.rt, "found_logit", -99.0) or ra.get("mismatch"):
            # RESEARCH E32: the anchor is often plain text (a product name in a card, a table cell),
            # not an element - the browser side finds that text and the copy in the same card / row
            if not boxes:
                el = self.env.nearest(anchor, group) if hasattr(self.env, "nearest") else None
                return el, f'DOMPilot near text "{anchor[:30]}" {conf:.2f}', score
            # E45 re-review: a check / uncheck line near TEXT - the text search found "Sam" in Samantha's row too and
            # ticked her box. Only a certain answer (nearest_sure: the text exactly, every place agreeing), or with a
            # plain text search, a text no other element / place of the page has; else the planner picks
            if hasattr(self.env, "nearest_sure"):
                el = self.env.nearest_sure(anchor, group)
            elif hasattr(self.env, "nearest") and not self._text_elsewhere(anchor, None, els):
                el = self.env.nearest(anchor, group)
            else:
                el = None
            try:
                shown = el is None and hasattr(self.env, "text") and _norm(anchor) in _norm(self.env.text())
            except Exception:
                shown = False
            if shown:
                raise StepFailed(f'{len(group)} elements are named "{group[0].label[:50]}" and the page does not say '
                                 f'which one is in the row of "{anchor[:50]}" (the text is in more than one place, or '
                                 "inside other names); pick the one you mean")
            return el, f'DOMPilot near text "{anchor[:30]}" {conf:.2f}', score
        el, why = self._copy_of(a, els, group, (a.label, anchor), boxes)
        # E45 re-review (I2, R1): a copy shown only because the mouse is still over its row (row 2 slid under it when
        # row 1 was deleted) is the closest of ONE - but the anchor's own row hides its copy: none here, the caller
        # hovers the anchor's row (an env without the check keeps the choice)
        if el is not None and hasattr(self.env, "hidden_copy_closer") and self.env.hidden_copy_closer(a, el):
            return None, f'DOMPilot near "{a.label[:30]}" ({why}) {conf:.2f}', score
        if el is None:
            raise StepFailed(f'{len(group)} elements are named "{group[0].label[:50]}" and the page does not say which '
                             f'of the two next to "{a.label[:50]}" is in its row (one is before it, one after it); pick '
                             "the one you mean")
        return el, f'DOMPilot near "{a.label[:30]}" ({why}) {conf:.2f}', score

    def _copy_of(self, a, els, group, texts=(), boxes: bool = False):
        """(the copy of `group` that belongs with anchor ELEMENT `a` - its card / row - or None, how it was chosen).
        E45 (integration finding 2): page order alone took the copy AFTER the anchor on a tie - right for cards (title,
        then its button), wrong for a table whose checkbox column comes first (`check "Select row" near "Bob"` ticked
        Carol's box). The anchor's own copy is one of the two copies around it in page order (nothing of another row
        lies between them); which one is told by
          1. the DOM (_dom_copy): the one sharing the deepest ancestor with the anchor element (same row / card),
          2. the list's structure: anchors like `a` (same role and place) and the copies alternate one to one - the
             k-th anchor goes with the k-th copy, before or after it as the whole list has it.
        Both decide and differ: a click takes the list's pairing, a check line is unsure. Neither decides: a click keeps
        the old page-order rule (closest; a tie -> after the anchor), a check / uncheck line (boxes) gets None - the
        planner picks, no row is ticked on a guess. E45 re-review (5): the anchor's twins around it - the card's image
        link and title link, one name and one href - are one anchor: page order is measured from the first / last of
        them (the image link before the title was one step closer to the previous card's button)."""
        order = {e.index: i for i, e in enumerate(els)}
        ai = order.get(a.index, 0)
        own = next((e for e in group if e.index == a.index), None)
        if own is not None:
            return own, "the anchor itself"
        copies = sorted(group, key=lambda e: order.get(e.index, 0))
        before = [e for e in copies if order.get(e.index, 0) < ai]
        after = [e for e in copies if order.get(e.index, 0) > ai]
        b, f = (before[-1] if before else None), (after[0] if after else None)
        if b is None or f is None:
            return (b or f), "the only copy on its side"
        pb, pf = order.get(b.index, 0), order.get(f.index, 0)
        twins = [order[e.index] for e in els if a.href and e.href == a.href and _norm(e.label) == _norm(a.label)
                 and pb < order[e.index] < pf]
        lo, hi = min(twins + [ai]), max(twins + [ai])
        dom = self._dom_copy(a, texts, b, f, els)
        st = self._paired_copy(a, els, copies, order)
        st = st if st is b or st is f else None
        if dom is not None and st is not None and dom is not st:
            return (None, "unsure") if boxes else (st, "list pairing")
        if dom is not None or st is not None:
            return (dom, "same row/card") if dom is not None else (st, "list pairing")
        if boxes:
            return None, "unsure"
        # closest in page order; on a tie prefer the one AFTER the anchor (title, then its button)
        return (b if lo - pb < pf - hi else f), "page order"

    def _dom_copy(self, a, texts, b, f, els):
        """The one of copies b / f the page puts with anchor element `a` (its card / row), else None.
        E45 re-review (integration finding 2): measured from the anchor ELEMENT (env.nearest_element - PlaywrightEnv:
        the deepest ancestor shared with it; a tie is no answer). The text search (env.nearest) found the anchor's text
        as a substring - "iPhone 15" also in card 1's "iPhone 15 Pro", "Sam" in "Samantha" - and the closer pair on
        screen won in both orders, called "same row/card": the 15 Pro was added, Samantha's box ticked. An env with only
        the text search is asked only for a text that no other element's name and no other place of the page's text
        contains; both orders: nearest() keeps the first of equally close candidates, so a tie is no answer."""
        def same(hit, cands):
            return next((c for c in cands if hit is not None and (hit is c or getattr(hit, "index", None) == c.index)),
                        None)
        if hasattr(self.env, "nearest_element"):
            try:
                return same(self.env.nearest_element(a, [b, f]), [b, f])
            except Exception:
                return None
        if not hasattr(self.env, "nearest"):
            return None

        def ask(t, cands):
            try:
                hit = self.env.nearest(t, cands)
            except Exception:
                return None
            return same(hit, cands)
        for t in dict.fromkeys(" ".join(str(x).split()) for x in texts if x and str(x).strip()):
            if self._text_elsewhere(t, a, els):
                continue
            one = ask(t, [b, f])
            if one is not None:
                return one if ask(t, [f, b]) is one else None
        return None

    def _text_elsewhere(self, t: str, a, els) -> bool:
        """The anchor text `t` is also inside another element's name (not anchor element `a` or its twin: same name,
        same href; a = None: any element) or shown more than once in the page's text - a text search may find it in
        another card / row."""
        n = _norm(t)
        if not n:
            return True
        for e in els:
            if a is not None and (e.index == a.index
                                  or (a.href and e.href == a.href and _norm(e.label) == _norm(a.label))):
                continue
            if n in _norm(e.label):
                return True
        if not hasattr(self.env, "text"):
            return False
        try:
            return _norm(self.env.text()).count(n) > 1
        except Exception:
            return True

    @staticmethod
    def _paired_copy(a, els, copies, order):
        """The copy paired with anchor `a` when the anchors like it (same role, place in the page and frame) and the
        copies alternate one to one through the whole list - name, box, name, box or box, name, box, name - else None."""
        ids = {e.index for e in copies}
        like = [order[e.index] for e in els if e.index not in ids and e.role == a.role
                and (e.path or "") == (a.path or "") and getattr(e, "frame", "") == getattr(a, "frame", "")]
        cs = [order.get(e.index, 0) for e in copies]
        n = len(cs)
        if n < 2 or len(like) != n or order.get(a.index) not in like:
            return None
        k = like.index(order[a.index])
        trailing = all(like[i] < cs[i] for i in range(n)) and all(cs[i] < like[i + 1] for i in range(n - 1))
        leading = all(cs[i] < like[i] for i in range(n)) and all(like[i] < cs[i + 1] for i in range(n - 1))
        return copies[k] if trailing or leading else None

    def _found(self, what: str, needs_element: bool = False) -> bool:
        """An element matching `what`, or (E37, bench F3) the page's visible text showing it: product names are
        often plain text, not elements, and a "no" there sent a loop down the wrong branch. E39 (finding 8): the
        text must show it as whole words ("Close" is not in "closed on Sundays"), and needs_element (the branch
        clicks that label: text cannot be clicked) skips the text."""
        if self._found_element(what):
            return True
        if needs_element or not hasattr(self.env, "text"):
            return False
        w = _norm(what)
        return len(w) >= 3 and re.search(rf"(?<!\w){re.escape(w)}(?!\w)", _norm(self.env.text())) is not None

    def _found_element(self, what: str) -> bool:
        # same rule as a normal action: the best element plus its exact duplicates (a list of
        # identical "level 7" links is still "found"); an even spread over the page is not
        # RESEARCH E16: the calibrated confidence said "found" on 37% of pages where the thing
        # was absent (softmax always picks something). The raw score of the best element is an
        # absolute relevance score (AUROC 0.954); threshold runtime.FOUND_LOGIT.
        r, _ = self._decide(f"click {what}")
        # (v1.5's learned p(none) < 0.5 gave 44% false "found" - E18 - so the raw score is used always)
        if r.get("top_logit", 0.0) < getattr(self.rt, "found_logit", 3.0):
            return False
        if getattr(self.rt, "laya", None) is not None:
            # RESEARCH E27: Laya's raw score stays high (~15) when the thing is absent, so Laya's
            # pick must also carry the words: most of the asked words in its label, or the label in them
            words = lambda s: {w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP}   # noqa: E731
            want, got = words(what), words(r["element"].label)
            return bool(want) and (len(want & got) >= max(1, (len(want) + 1) // 2) or (got and got <= want))
        return True

    def _pick(self, st: Stmt, ctx: Stmt | None):
        els = self.env.observe()
        el = next((e for e in els if e.index == st.args[0]), None)
        if st.seen is not None:
            # the page may have been read again while the planner wrote this (E31): numbers can
            # shift, so find the element it was shown - same kind, label, link and frame, and the
            # same copy among identical ones
            shown = next((e for e in st.seen if e.index == st.args[0]), None)
            key = (lambda e: (e.role, e.label, e.href, getattr(e, "frame", "")))
            if shown is None:
                el = None
            else:
                nth = [e.index for e in st.seen if key(e) == key(shown)].index(shown.index)
                same = [e for e in els if key(e) == key(shown)]
                el = same[nth] if nth < len(same) else None
        if el is None:
            raise StepFailed(f"there is no element number {st.args[0]} on the page now")
        op, value, enter = "CLICK", "", False
        if ctx is not None and ctx.kind in ("type", "select", "search"):
            op = "SELECT" if ctx.kind == "select" else "TYPE"
            value, enter = ctx.args[0], ctx.kind == "search"
        if ctx is not None and ctx.kind in CHECK_KINDS and _checkable(el):
            # E41: a picked checkbox is still ticked only if it is not ticked yet; stored as a check line (re-review:
            # with its anchor among identical boxes; a picked element that is no checkbox is stored as a click below -
            # a stored check line on it failed on every replay)
            # E45 (integration finding 10): the action is recorded under the line stored for it. As "check Select row"
            # one of identical boxes became a memory decision (label + nth), and a later plain `check "Select row"`
            # ticked that row with no model call; a box with copies and no anchor is recorded under the pick's
            # description, which no line looks up (as for a click). E45 re-review: the irreversible-action check then
            # reads the box's label, not the description - "Bob's row, the user to delete" is no tick that deletes
            verb = ctx.kind.split("_")[0]
            anchor = self._copy_anchor(el, els, boxes=True)
            copies = sum(e.role == el.role and e.label.lower() == el.label.lower() for e in els)
            described = not anchor and copies >= 2
            command = (f"{verb} {el.label} near {anchor}" if anchor
                       else f"{verb} {st.args[1]}" if described else f"{verb} {el.label}")
            self._toggle_to(el, verb == "check", command, how="LLM picked", words=el.label if described else None)
            self.stats["slow"] += 1
            try:
                self.replaced[id(st)] = (st, parse(f"{verb} {q(el.label)} near {q(anchor)}" if anchor
                                                   else f"{verb} {q(el.label)}"))
            except PlanError:
                pass
            return
        anchor = self._copy_anchor(el, els) if op == "CLICK" else ""     # (read on the page the pick was made on)
        self._do_action(el, op, value, enter, st.args[1], how="LLM picked")
        self.stats["slow"] += 1
        # next time this is a plain line (element numbers change from page to page, labels do not)
        if op == "CLICK":
            line = f"click {q(el.label)} near {q(anchor)}" if anchor else f"click {q(el.label)}"
        elif op == "TYPE":
            line = f"search {q(value)}" if enter else f"type {q(value)} into {q(el.label)}"
        else:
            line = f"select {q(value)} from {q(el.label)}"
        try:
            self.replaced[id(st)] = (st, parse(line))
        except PlanError:
            pass

    def _copy_anchor(self, el, els, boxes: bool = False) -> str:
        """For one of several identical elements: a label next to it (its card / row) that a `near` line maps back to
        this very copy, else "". E45 (integration finding 2): the label just before it was the PREVIOUS row's name in a
        table whose checkbox column comes first - the stored `check "Select row" near "Alice"` ticked Alice's box on
        every replay. Candidates: the closest label before and after it that no other element has; the one that
        `near` (_copy_of) maps to this copy by the page or the list's structure first, then by page order.
        E45 re-review (5): a name whose elements all lead to one place - a card's image link and title link - is one
        name (as exact_match and _remembered count it); a replay finds any of them first, so each must map here."""
        group = [e for e in els if e.role == el.role and e.label.lower() == el.label.lower()]
        i = next((n for n, e in enumerate(els) if e.index == el.index), None)
        if len(group) < 2 or i is None:
            return ""
        ids = {e.index for e in group}
        names: dict[str, list] = {}
        for e in els:
            names.setdefault(_norm(e.label), []).append(e)

        def fit(e) -> bool:
            same = names[_norm(e.label)]
            return (bool(e.label.strip()) and e.index not in ids
                    and (len(same) == 1 or (all(x.href for x in same) and len({x.href for x in same}) == 1)))
        cands = [next((e for e in reversed(els[:i]) if fit(e)), None), next((e for e in els[i + 1:] if fit(e)), None)]
        maps = []
        for a in cands:
            if a is None:
                continue
            got = [self._copy_of(t, els, group, (t.label,), boxes) for t in names[_norm(a.label)]]
            if all(c is not None and c.index == el.index for c, _ in got):
                maps.append((a, all(why in ("same row/card", "list pairing") for _, why in got)))
        for sure in (True, False):
            for a, s in maps:
                if s == sure:
                    return a.label
        return ""

    def _do_action(self, el, op, value, press_enter, command, how, field_key: str = "", check_line: bool = False,
                   words: str | None = None):
        if self.stats["actions"] >= self.max_actions:
            raise Stop(f"action budget ({self.max_actions}) used up")
        # (E41: the verb of a check line is no part of the words - `check "Out of stock"` is not "check out". Re-review:
        # only for a check / uncheck line; any other command - a pick described "check out now" - is read as written.
        # E45 re-review: `words`, when given, are read instead - a picked box recorded under the pick's description)
        said = words if words is not None else (command.split(None, 1)[-1] if check_line else command)
        if not self.allow_irreversible and (RISKY.search(el.label) or RISKY.search(said)):
            raise Stop(f'needs permission: "{el.label}" looks irreversible (run with --allow-irreversible)')
        here = self.env.url.split("#")[0].split("?")[0]
        page_els = self.env.observe()
        opened = self._dialog_opening(here, page_els)
        spot = pressed = None
        if op == "CLICK" and COMMIT.search(el.label):
            spot = (here, el.label.strip().lower())
            inputs = self._inputs.get(here, {})
            # E37 (bench F5): new input on this page re-arms its submit buttons - trying a second coupon after the
            # first was rejected is not "the same submit again". E39 (findings 5, 11, 13): only input that CHANGED
            # since that press - re-filling the same values and pressing again is the E23 re-submit this guard
            # is for; opening a dropdown or ticking a box twice changes nothing. Re-review: a button inside a
            # dialog belongs to that opening of the dialog - the same team saved for the NEXT person, in an edit
            # dialog opened by that person's Edit, is another form (a bulk edit), not a re-submit; the same
            # opener again, or a page button, keeps the rule
            state = (opened if getattr(el, "dialog", False) else None, inputs)
            # E45 re-review: a refusal shown to the planner (_refusal_shown) re-arms only after a stepper on this page
            stepped = self._stepped.get(here, -1) > self._contested.get(spot, self.max_actions + 1)
            if (spot in self.committed and self._pressed.get(spot) == state and not self._rejected.get(spot)
                    and not stepped):
                raise Stop(f'stopped before pressing "{el.label}" a second time on this page '
                           "(it may submit again); check the page and decide")
            pressed = (state[0], dict(inputs))
        create = None
        if op == "CLICK" and CREATE.search(el.label):
            # creating things (a playlist, an item) happens once per run: a `do` replayed inside a
            # loop must not create one per round (RESEARCH E25: 7 playlists named alike)
            create = ("create", el.label.strip().lower())
            if create in self.committed:
                raise Stop(f'stopped before pressing "{el.label}" again: this run already created '
                           "something with it - put one-time steps before the loop")
        result = {"element": el, "op": op, "value": value, "command": command}
        if hasattr(self.env, "text"):
            try:
                self._text_before = self.env.text()       # raw: its line breaks end sentences (E39)
            except Exception:
                self._text_before = None
        url = self.env.url
        self._url_before = url
        self._dialog_before = {(e.role, e.label) for e in page_els if getattr(e, "dialog", False)}
        same = [e for e in page_els if e.role == el.role and e.label == el.label]
        nth = next((n for n, e in enumerate(same) if e.index == el.index), 0)
        before = self._text_before if hasattr(self.env, "text") else None
        try:
            outcome = self.env.act(result, press_enter)
        except Stop:                                      # the user pressed Stop
            raise
        except Exception as e:                            # element gone, page changed, ...
            # E45 (integration finding 5): a press is recorded only once it happened - a Confirm that stayed disabled
            # (NotEnabled) and was enabled by the planner's patch is pressed for the first time, not "a second time".
            # An error that does not say the click never happened still counts as a press (it may have submitted).
            if not _not_pressed(e):
                self._record_press(spot, pressed, create, (False, {}, {}))
            raise StepFailed(f"the browser could not do it: {type(e).__name__}")
        self._record_press(spot, pressed, create,
                           self._press_refused(spot, before, url) if spot is not None else (False, {}, {}))
        doubt = None
        if isinstance(outcome, dict) and outcome.get("unsure"):
            # re-review of E45: the env says a pop-under took the click and the page changed anyway. E48 (e46 public,
            # animekai): the change is the click working - every click there opens a pop-under, and sending each
            # correct `done` back to the planner cost a call per run. Kept as a doubt (the planner looks before
            # `done`) only where a missed or doubled press matters - adding, buying, submitting, creating; a toggle
            # like "Dub" or a link to an episode is only logged
            if (COMMIT.search(el.label) or RISKY.search(el.label) or CREATE.search(el.label)
                    or re.search(r"\b(add|cart|buy|pay)\b", el.label, re.I)):
                doubt = (self.stats["actions"], str(outcome["unsure"]))
                self._press_doubts.append(doubt)
            else:
                self.say(f"  [note] {outcome['unsure']}")
        self.stats["actions"] += 1
        if op == "CLICK" and STEPPER.search(el.label):
            self._stepped[here] = self.stats["actions"]   # (E45 re-review: "Increase quantity" before a retry)
        self.calls_since_action = 0
        self._put.append((op, _norm(value) if op != "CLICK" else _norm(el.label)))
        self._acted_at = (time.monotonic(), _page_of(self.env.url))
        self._note_input(here, el, op, value, how, field_key)
        source = "memory" if how == "memory" else ("dropdown" if how.startswith("dropdown") else "model")
        self.acted.append((url, command, el.role, el.label, nth, source))
        # a training example for the executor (RESEARCH E35): the page it saw, the command, what was done
        self.examples.append({"url": url, "title": getattr(self.env, "title", ""), "command": command, "op": op,
                              "elements": [[e.role, e.label] for e in page_els[:120]],
                              "target": next((n for n, e in enumerate(page_els[:120]) if e.index == el.index), -1),
                              "source": how, "history": list(getattr(self.rt, "history", [])[-6:])})
        what = f'{op} {el.role} "{el.label[:50]}"' + (f" = {value}" if op != "CLICK" else "")
        self.log.append(f"{command} -> {what} ({how})")
        self.say(f"  {what}   [{how}]")
        if doubt is not None:
            self.log.append(f"note: {doubt[1]}")

    def _dialog_opening(self, here: str, els) -> tuple | None:
        """Which opening of a dialog page `here` shows now (re-review of E39): a dialog open at this action that the
        action before did not see here (it closed, or another page was in between) is a new opening, named by the
        element that opened it - the action before, on this page ("Edit" of Neha's row is another form than "Edit"
        of Karan's; the same "Edit" again is the same form). None = no dialog was opened on this page yet."""
        now = any(getattr(e, "dialog", False) for e in els)
        if now and self._dialog_last != (here, True):
            last = self.acted[-1] if self.acted else None
            if last is not None and last[0].split("#")[0].split("?")[0] == here:
                self._openings[here] = ("opened by", last[2], last[3].strip().lower(), last[4])
            else:
                self._openings[here] = ("opening", len(self.acted))     # it came with the page
        self._dialog_last = (here, now)
        return self._openings.get(here)

    def _record_press(self, spot, pressed, create, verdict: tuple) -> None:
        """A commit / create button WAS pressed: from now on the same press again is stopped (E23, E25), unless this
        one was refused (E42). verdict: _press_refused's (refused, the sentences that refused it, the REJECTED-word
        sentences on the page after it)."""
        if spot is not None:
            refused, refusal, after = verdict
            self.committed.add(spot)
            self._pressed[spot] = pressed
            self._rejected[spot] = refused
            self._refusals[spot] = refusal if refused else {}
            self._after_press[spot] = after
            self._contested.pop(spot, None)
        if create is not None:
            self.committed.add(create)

    def _press_refused(self, spot, before: str | None, url: str) -> tuple[bool, dict, dict]:
        """E42 (bench F14): the press just made was REJECTED - the page shows an error sentence it did not show before
        the press ("Add items worth Rs 601 more to use FLAT200"). Pressing it again, after fixing the cause (a higher
        quantity), is a retry, not the E23 re-submit; a press that worked shows no new error, so the guard stays.
        E45 (integration findings 4, 8): decided once, right after the press (the shop's message is gone after the
        stepper re-renders the cart; a clock read at the next press made a "new" sentence) - on the same page only,
        sentences compared as _new_errors does (numbers aside, against the whole text before: a ticking
        "Flash sale ends in 00:04:59 | ... minimum order Rs 499" is the same sentence a second later), and not when
        what the press added also says it worked ("Booking confirmed! A photo ID is required at check-in").
        E45 re-review: (3) the same page is the same path - a refusal that redirects to cart?error=min stayed there;
        (4) the refusal of this button's last press again with a new number ("Rs 601 more" -> "Rs 101 more") is a new
        refusal when that sentence stood still from the last press to this one (no clock) and still reads so on a
        second read after the press. Returns (refused, {_ekey: sentence} that refused it, {_ekey: sentence} of the
        REJECTED-word sentences after it)."""
        if before is None or not hasattr(self.env, "text") or _path_of(self.env.url) != _path_of(url):
            return False, {}, {}
        try:
            now = self.env.text()
        except Exception:
            return False, {}, {}
        old = _ekey(before)
        was = {_ekey(s): s for s in error_sentences(before)}
        rejected = [s for s in error_sentences(now) if REJECTED.search(s)]
        after = {_ekey(s): s for s in rejected}
        last, stood = self._refusals.get(spot, {}), self._after_press.get(spot, {})
        fresh, renumbered = {}, {}
        for s in rejected:
            k = _ekey(s)
            if k not in was and k not in old:
                fresh[k] = s
            elif k in last and k in was and was[k] != s and stood.get(k) == was[k]:
                renumbered[k] = s
        if renumbered:
            try:
                again = set(error_sentences(self.env.text()))
            except Exception:
                again = set()
            fresh.update((k, s) for k, s in renumbered.items() if s in again)
        if not fresh:
            return False, {}, after
        added = [p for p in re.split(r"\n|(?<=[.!?])\s+", now) if p.strip() and _ekey(p) not in old]
        if any(SUCCESS.search(p) for p in added):
            return False, {}, after
        return True, fresh, after

    def _note_input(self, here: str, el, op: str, value: str, how: str, field_key: str = "") -> None:
        """What this run has put into the fields of page `here` (E39): a submit button pressed again re-arms only if
        this changed since its last press. A checkbox counts as ticked by this run when clicked an odd number of
        times; a radio is the choice of its group (same place in the page structure); a custom dropdown is the
        option chosen for its field."""
        state = self._inputs.setdefault(here, {})
        label = el.label.strip().lower()
        if op in ("TYPE", "SELECT"):
            state[("field", label)] = value
        elif op == "CLICK" and el.role == "checkbox":
            if state.pop(("check", label), None) is None:
                state[("check", label)] = True
        elif op == "CLICK" and el.role == "radio":
            state[("radio", el.path)] = label
        elif op == "CLICK" and how == "dropdown: option":
            state[("dropdown", field_key.strip().lower())] = label

    # --- LLM-backed statements --------------------------------------------------------------
    def _do(self, subgoal: str) -> None:
        if getattr(self.rt, "virtual", False) and self._do_by_dompilot(subgoal):
            return None
        key = f"{urlparse(self.env.url).netloc}|{subgoal.strip().lower()}"
        staged = None
        if key in self.skills:
            self.stats["skill_hits"] += 1
            body = drop_reports(parse(self.skills[key]))
            self.say(f'  [skill] reusing "{subgoal}"')
        else:
            self.stats["expansions"] += 1
            els = self.env.observe()
            body = self._llm("expand", subgoal=subgoal, page=page_text(self.env, els))
            if any(s.kind in ("do", "pick") for s in walk(body)):
                raise StepFailed(f'the expansion of "{subgoal}" may only use plain actions')
            # E36 (audit x6): a check like `if found "Remove": done ... else: report ...` made the whole
            # expansion rejected (a wasted call + a patch). The check is fine; its report never asks the LLM:
            # dropped, or under an if/else it fails the check (a patch, so the expansion is not stored)
            n = sum(s.kind == "report" for s in walk(body))
            body = drop_reports(body)
            if n:
                self.say(f'  [do] {n} report line(s) in the expansion: dropped, or a failed check under an if')
            if not body:
                raise StepFailed(f'the expansion of "{subgoal}" has no actions, only a report')
            # a reply with no action (only `done`, or a check that ends in done) says how THIS page is: true
            # now, not a way to do it later. Stored as written, so a reuse whose check fails is a patch too
            staged = to_text(body) if any(s.kind in ACTIONS for s in walk(body)) else None
        patches = self.stats["patches"]
        self._do_depth += 1
        try:
            self._block(body)
        except Done as d:                                 # the SUB-goal is done, not the task (E32: an
            self.say(f'  [do] "{subgoal}" done: {d}')     # expansion's done ended a run before checkout)
        finally:
            self._do_depth -= 1
        # E36: stored only now, after the body ran with no failed line (a Stop or ask skips this). It used to
        # be stored before it ran, so bodies that failed were reused (audit: 6 of 7 logged reuses did not help)
        if staged is not None and self.stats["patches"] == patches and _parses(staged):
            self.skills[key] = staged
        return None

    def _do_by_dompilot(self, subgoal: str) -> bool:
        """v1.5: DOMPilot works through the sub-goal itself until it answers "done".
        True = finished; False = unsure part-way -> the LLM expands what is left."""
        for _ in range(DO_MAX_STEPS):
            r, _ = self._decide(subgoal)
            if r["status"] == "done":
                self.log.append(f'do "{subgoal}" -> done (DOMPilot)')
                self.say(f'  [do] "{subgoal}" done')
                return True
            if r["status"] != "act":
                self.say(f'  [do] DOMPilot unsure ({r["reason"]}); asking the LLM')
                return False
            self._do_action(r["element"], r["op"], r["value"], False, f"do {subgoal}",
                            how=f"DOMPilot do {r['confidence']:.2f}")
            self.stats["fast"] += 1
        return False

    def _patch(self, stmts: list[Stmt], i: int, error: str) -> list[Stmt]:
        st = stmts[i]
        self.stats["patches"] += 1
        self.say(f"  ! {st.src}: {error}")
        # E41 (cross/patch-history): the planner is shown what already failed for this step - the original line and
        # every replacement of it - and the log says FAILED, so it stops writing a line that failed (15 of 24 failed
        # public runs ended "stuck" that way). A patch line that fails is marked in the program as its original.
        o = self._origin.get(id(st))
        root = o[1] if o is not None and o[0] is st else st
        tried = self._attempts.setdefault(id(root), (root, []))[1]
        before = "\n".join(f"- {line}: {err[:200]}" for line, err in tried[-6:])
        tried.append((st.src, error))
        self.log.append(f"FAILED {st.src}: {error[:200]}")
        mark = root if any(s is root for s in walk(self.program)) else st
        els = self.env.observe()
        # E37 (bench signup-recovery): a step failed because the action before it was refused by the page (a form
        # error) - the planner must see that message, which may be past the page-text excerpt it is shown
        news = self._fresh_errors()
        if news and "the page shows" not in error and "the page says" not in error:
            error = f"{error}. After the last action the page shows: " + " | ".join(f'"{h[:120]}"' for h in news)
            self._refusal_shown(news)
        lines = self._llm("patch", program=to_text(self.program, mark=mark), failing=st.src, error=error,
                          page=page_text(self.env, els), **({"tried": before} if before else {}))
        for s in walk(lines):
            self._origin[id(s)] = (s, root)
            if s.kind == "pick":
                s.ctx = st                                # op + value come from the failing line
                s.seen = els                              # its number is from THIS list
        # a single plain replacement is kept for later loop rounds; `pick` (element numbers
        # change from page to page), `report` and `done` are one-off. E39: not for a line that already worked as
        # written in an earlier round (finding 20: round 3's patch overwrote "Load more" for every round - the E37
        # loop rule only saw multi-line patches), nor for a check (finding 18: the patch is for this page)
        if (len(lines) == 1 and lines[0].kind not in ("pick", "report", "done") and st.kind not in CHECKS
                and id(st) not in self.ran_ok):
            stmts[i] = lines[0]
        return lines


def walk(stmts):
    for s in stmts:
        yield s
        yield from walk(s.body)
        yield from walk(s.orelse)


def drop_reports(stmts: list[Stmt], checked: bool = False) -> list[Stmt]:
    """A `do` expansion whose report lines never call the LLM (E36). Under an if/else a report means the
    expansion's own check failed, so it becomes an internal `fail` (a patch when reached); dropping it hid
    that failure and the expansion was stored as if it worked (review of E36). Elsewhere a report is only
    a request to see the page: dropped, and a block left with nothing to run goes too. A `fail` keeps the
    report's text as its src, so to_text() stores the check as written and a reuse fails the same way."""
    out = []
    for st in stmts:
        if st.kind == "report":
            if checked:
                out.append(replace(st, kind="fail"))
            continue
        if st.kind in BLOCKS:
            inner = checked or st.kind in ("if_found", "if_text")
            body, orelse = drop_reports(st.body, inner), drop_reports(st.orelse, inner)
            if not body and not orelse:
                continue
            st = replace(st, body=body, orelse=orelse)
        out.append(st)
    return out


def _parses(text: str) -> bool:
    try:
        parse(text)
        return True
    except PlanError:                                 # e.g. an `if` whose only branch left is its else
        return False


# E36 (audit x12): the field a TYPE / SELECT names vs the label of the input DOMPilot chose
FIELD_GENERIC = {"box", "field", "input", "textbox", "textarea", "area", "text", "dropdown", "drop", "down", "menu",
                 "list", "select", "option", "options", "entry", "form", "here", "your", "my", "enter", "value"}
# words many different fields share: alone they do not show it is the same field ("full name" vs "Username")
FIELD_WEAK = {"name", "address", "number", "code", "date", "line", "id"}
# "contact" (Contact number / Contact no.) is how the bench's Indian forms name the phone field
FIELD_SYNONYMS = [{"email", "mail"}, {"username", "user", "login"}, {"password", "pass", "passcode"},
                  {"search", "find", "query", "q", "filter"}, {"phone", "telephone", "mobile", "tel", "contact"}]
FIELD_STEM = 6             # describe / description: words that start with the same 6+ letters


def _runs(words: list[str]) -> set[tuple[str, int]]:
    """(the letters of a run of 1-3 neighbouring words, how many words): "PIN code" -> pin, code, pincode."""
    return {("".join(words[i:j]), j - i) for i in range(len(words)) for j in range(i + 1, min(i + 4, len(words) + 1))}


def _named_by_options(label: str, options: list[str]) -> bool:
    """A <select> with no label of its own is named by its options' text, cut at 80 characters ("1900 1901 ... 1915",
    "January ... November Dec"): every word of the label is an option word (the last may be cut short)."""
    words = {w for o in options for w in re.findall(r"[^\W_]+", o.lower())}
    lw = re.findall(r"[^\W_]+", label.lower())
    # E47 (e46 admin-invite-user): a real one-word label ("Role") whose placeholder option says "Choose a role" is NOT
    # named by its options - `select "Support" from "Team"` landed on Role. Option-text names are long (cut at 80).
    return len(lw) >= 3 and all(w in words for w in lw[:-1]) and any(w.startswith(lw[-1]) for w in words)


def field_fits(field: str, label: str, op: str = "TYPE", value: str = "", options=None) -> bool:
    """Does an input labelled `label` look like the field the command names? A shared word, a 4+ letter word
    of one inside a word of the other (phone / Telephone), the same stem (describe / Description), the same
    letters in neighbouring words (pincode / "Enter delivery PIN code"), a synonym (Login / Username,
    q / search, contact / phone) when neither side also names another kind of field ("Login password" is
    not the username), or a label made only of the field's words ("Your name" for "full name" - but not
    "Address" for "email address": email is a field of its own). A <select> whose label lists the option
    fits. Field words that say nothing ("the field", "dropdown") leave nothing to check (a SELECT of an
    option that is not there fails in the browser); a label with no words gives nothing to compare and is
    refused (the patch shows the element list). Replayed on the 37 TYPE/SELECT picks Laya acted on in
    laya_gates.jsonl: keeps all 26 of the asked field, refuses the 10 TYPEs into another field (the 11th, a
    SELECT into another dropdown, asks for an option that dropdown does not have)."""
    norm = lambda s: " ".join(s.lower().split())                                  # noqa: E731
    if op == "SELECT" and value and norm(value) in norm(label):
        return True
    # E41 (dq-date-picker/year-select): an unlabelled <select> whose options (Element.options) have the value - its
    # cut label held 1900-1915 only, so "2025" did not fit "Year"; a select with a label of its own still must fit
    if (op == "SELECT" and value and options and norm(value) in {norm(o) for o in options}
            and _named_by_options(label, options)):
        return True
    # any letters, not only a-z: a non-ASCII field used to leave "nothing to check" (review of E36)
    fw, lw = re.findall(r"[^\W_]+", field.lower()), re.findall(r"[^\W_]+", label.lower())
    want = set(fw) - STOP - FIELD_GENERIC
    got = set(lw) - STOP
    if not want:
        return True
    strong = (want - FIELD_WEAK) or want
    if strong & got:
        return True
    # the same letters split differently; one side must be 2+ words, else it is a plain shared (weak) word
    rf, rl = _runs(fw), _runs(lw)
    if any(len(s) >= 4 and (n > 1 or m > 1) for s, n in rf for t, m in rl if s == t):
        return True
    for a in strong - FIELD_WEAK:
        for b in got - FIELD_WEAK:
            short, long_ = sorted((a, b), key=len)
            if (len(short) >= 4 and short in long_) or (len(short) >= FIELD_STEM and a[:FIELD_STEM] == b[:FIELD_STEM]):
                return True
    kinds = lambda ws: {i for i, g in enumerate(FIELD_SYNONYMS) if ws & g}      # noqa: E731
    if kinds(want) and kinds(want) == kinds(got):
        return True
    core = got - FIELD_GENERIC
    return bool(core) and core <= want and not kinds(strong)


def load_skills() -> dict:
    try:
        return json.loads(SKILLS_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_skills(skills: dict) -> None:
    SKILLS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SKILLS_FILE.write_text(json.dumps(skills, indent=1), encoding="utf-8")
