"""DOMPilot's element list -> laya-browser's page format, and laya's answer -> DOMPilot's (op, target).

Used by laya_eval.py (offline, Mind2Web) and, if adopted, by the runtime (RESEARCH H27).

Mapping (mirrors laya-browser's own Mind2Web converter, code/finetune/convert_mind2web.py):
  link / button / checkbox / radio -> one "click" action
  input (text box, textarea)       -> a "fill" action and a "click" action on the same node
  select                           -> one "select" action per option (first 8; the select's label if unknown)
  + page controls wait / scroll_down / scroll_up (in laya's training data; DOMPilot can't do them -> defer)
History "[role] label -> OP: value" (DOMPilot / Mind2Web action_reprs) -> laya's {"action", "kind", "text", "page_changed"}.
"""
import math
import re
import time

from laya_model import build_request

ROLE = {"link": "link", "button": "button", "input": "textbox", "select": "combobox",
        "checkbox": "checkbox", "radio": "radio"}
OP_TO_DOMPILOT = {"CLICK": "CLICK", "TYPE_TEXT": "TYPE", "SELECT": "SELECT"}
CONTROLS = [{"id": "wait", "kind": "wait", "label": "Wait for the page to update", "node": None},
            {"id": "scroll_down", "kind": "scroll", "label": "Scroll down", "node": None, "delta": 600},
            {"id": "scroll_up", "kind": "scroll", "label": "Scroll up", "node": None, "delta": -600}]
REPR_RE = re.compile(r"^(?P<what>.*?)\s+->\s+(?P<op>[A-Z]+)(?::\s*(?P<val>.*))?$")


def filled_from(history) -> dict:
    """{field label (lower case): value} typed / selected earlier in this run, from the history.
    Laya expects each field's CURRENT value (its rules: "do not choose a field that already contains
    the requested value"); with every field shown empty it re-filled Username instead of Password
    (RESEARCH E28). laya-browser's own Mind2Web converter fills them the same way."""
    out = {}
    for r in history:
        m = REPR_RE.match(" ".join(str(r).split()))
        if m and m.group("op") in ("TYPE", "SELECT"):
            out[re.sub(r"^\[[^\]]*\]\s*", "", m.group("what")).strip().lower()] = (m.group("val") or "").strip()
    return out


def make_page(items, url="", title="", text="", options=None, filled=None) -> dict:
    """items: [(role, label)] in DOMPilot's order; node = position in items. options: {i: [option text]}.
    filled: {label lower: current value} (filled_from(history))."""
    actions, filled = [], filled or {}
    for i, (role, label) in enumerate(items):
        base = {"node": i, "label": label, "role": ROLE.get(role, "generic")}
        now = filled.get(" ".join(label.split()).lower(), "")
        if role == "input":
            actions.append({**base, "id": f"fill:{i}", "kind": "fill", "value": now, "current_value": now})
            actions.append({**base, "id": f"click:{i}", "kind": "click"})
        elif role == "select":
            for k, o in enumerate(((options or {}).get(i) or [label])[:8]):
                actions.append({**base, "id": f"select:{i}:{k}", "kind": "select", "value": o,
                                "label": f"{label} → {o}", "current_value": now})
        else:
            actions.append({**base, "id": f"click:{i}", "kind": "click"})
    return {"url": url, "title": title, "text": text, "actions": actions + [dict(c) for c in CONTROLS]}


def history_of(reprs) -> list:
    out = []
    for r in reprs:
        m = REPR_RE.match(" ".join(str(r).split()))
        if not m:
            continue
        op = m.group("op")
        out.append({"action": m.group("what"), "kind": {"CLICK": "click", "TYPE": "fill", "SELECT": "select"}.get(op, op.lower()),
                    "text": m.group("val") or None, "page_changed": op == "CLICK"})
    return out


DOMPILOT_TO_OP = {v: k for k, v in OP_TO_DOMPILOT.items()}


def decide(model, items, goal, history=(), url="", title="", text="", options=None, op_hint=None, short=None) -> dict:
    """One laya-browser forward pass over DOMPilot's candidates.

    op_hint ("CLICK" / "TYPE" / "SELECT"): the plan language already knows the operation -> ask only that
    operation's target question (one sequence instead of 3-4: ~3x faster) and skip "which operation".
    short: the request without the rules text (RESEARCH E36 A/B, DOMPILOT_LAYA_SHORT); None = the model's
    config.short_format (a DOMPilot fine-tune is trained short).

    Returns op (DOMPilot names; or laya's DONE / BLOCKED / WAIT / SCROLL_*), target (index into items or None),
    p_op, p_target, elem_p (per item: max over element operations of p(op) * p(item | op)), elem_logit (per item:
    raw score in the chosen operation's target question; -inf if not offered there), top_logit, and the fallback:
    the item with the highest elem_p (what laya would click if made to act). RESEARCH E36, what Laya read:
    questions asked, seqs (sequences encoded: the questions, or their chunks + the final round), passes,
    tokens_sum / tokens_max over those sequences, cached (passes answered from the cache), short."""
    t0 = time.perf_counter()
    if short is None:
        short = bool(getattr(model.config, "short_format", False))
    state, questions, targets, controls = build_request(make_page(items, url, title, text, options, filled_from(history)),
                                                        goal, history_of(history), model.config.page_text_chars, short)
    if op_hint and DOMPILOT_TO_OP[op_hint] not in targets:
        op_hint = None            # e.g. "choose the large size" on radio buttons: no <select> -> let Laya decide
    if op_hint:
        lop = DOMPILOT_TO_OP[op_hint]
        questions = {lop.lower() + "_target": questions[lop.lower() + "_target"]}
    info = []
    ans = model._predict_chunked(state, questions, info)
    if op_hint:
        op, p_ops = lop, {lop: 1.0}
    else:
        op, p_ops = ans["operation"]["choice"], ans["operation"]["probabilities"]
    elem_p = [0.0] * len(items)
    elem_op = [None] * len(items)
    for lop_, cands in targets.items():
        if lop_.lower() + "_target" not in ans:
            continue
        q = ans[lop_.lower() + "_target"]["probabilities"]
        for key, act in cands.items():
            p = p_ops.get(lop_, 0.0) * q.get(key, 0.0)
            if p > elem_p[act["node"]]:
                elem_p[act["node"]], elem_op[act["node"]] = p, lop_
    target, p_target, value = None, 0.0, ""
    elem_logit = [-math.inf] * len(items)
    if op in targets:
        tq = ans[op.lower() + "_target"]
        act = targets[op][tq["choice"]]
        target, p_target = act["node"], tq["probabilities"][tq["choice"]]
        value = act.get("value", "") if op == "SELECT" else ""
        for key, a in targets[op].items():
            elem_logit[a["node"]] = max(elem_logit[a["node"]], tq["logits"][key])
    fb = max(range(len(items)), key=elem_p.__getitem__) if items else None
    return {"op": OP_TO_DOMPILOT.get(op, op), "target": target, "select_value": value,
            "p_op": p_ops[op], "p_target": p_target, "confidence": p_ops[op] * (p_target if target is not None else 1.0),
            "fallback_target": fb, "fallback_op": OP_TO_DOMPILOT.get(elem_op[fb]) if fb is not None else None,
            "elem_p": elem_p, "elem_logit": elem_logit, "top_logit": max(elem_logit) if items else -math.inf,
            "ms": round((time.perf_counter() - t0) * 1000, 1),
            "questions": len(questions), "seqs": sum(i["seqs"] for i in info), "passes": len(info),
            "tokens_sum": sum(i["tokens"] for i in info), "tokens_max": max((i["max"] for i in info), default=0),
            "cached": sum(i["cached"] for i in info), "short": short}


VALUE_RES = [re.compile(p, re.I) for p in (
    r'^(?:type|enter|input|write|put|fill in)\s+"(?P<v>[^"]+)"',               # type "x" into ...
    r'^(?:type|enter|input|write|put)\s+(?P<v>.+?)\s+into\s+\S.*$',
    r'^(?:type|enter|input|write|put)\s+(?P<v>.+?)\s+(?:in|on|as)\s+(?:the\s+)?\S.*$',
    r'^(?:select|choose|pick)\s+"(?P<v>[^"]+)"',
    r'^(?:select|choose|pick)\s+(?P<v>.+?)\s+(?:from|in|on)\s+(?:the\s+)?\S.*$',
    r'^search\s+(?:for\s+)?"?(?P<v>.+?)"?$',
    r'^fill\s+.+?\s+with\s+"?(?P<v>.+?)"?$',
    r'"(?P<v>[^"]+)"')]


def value_from(command: str) -> str:
    """The text to type / option to select, read from the command (laya-browser writes no values;
    v1's MiniLM value head did this before). Plan-language statements pass their value directly."""
    c = " ".join(command.split())
    for rx in VALUE_RES:
        m = rx.search(c)
        if m:
            return m.group("v").strip()
    return ""
