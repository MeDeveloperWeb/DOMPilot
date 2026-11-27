r"""
Phase 4: is the model's confidence honest? (CPU, seconds)

    .venv\Scripts\python dompilot\calibrate.py checkpoints/run4/checkpoints/official_val_top50.jsonl
    .venv\Scripts\python dompilot\calibrate.py <fit.jsonl> --eval <other.jsonl>    # fit on one, check on another

Input = per-step records written by official_eval.py (logits included).
Event being predicted = "step success" (right element AND right op/value), because that's
what the runtime acts on. Confidence = p(element) x p(op), as in model.decode.

What it does (Guo et al. 2017; Geifman & El-Yaniv 2017; Nixon et al. 2019):
1. ECE with 15 equal-width bins and 15 equal-mass bins, Brier score  -> how honest
2. temperature scaling: one number T per head, chosen to minimise NLL on the fit set.
   T > 1 = that head is over-confident. Shown as a diagnostic only: calibrating each head
   separately does not calibrate their product (seen on run 2: product became under-confident).
   So the confidence used = joint Platt scaling, sigmoid(a*logit(p)+b) fitted on "step right?".
   Both keep accuracy; Platt also keeps the order of steps by confidence.
3. risk-coverage: if we only act when confidence >= tau, how many steps do we act on
   (coverage) and how often are those right? Pick tau so the 95% upper bound of the
   error (Wilson interval) stays under a target -> below tau, hand back to the planner.
Saves calibration.json next to the input (temperatures + thresholds) for the runtime.
"""

import argparse
import json
import math
from pathlib import Path

import numpy as np

OPS = ["CLICK", "TYPE", "SELECT"]
BINS = 15
TEMPS = np.exp(np.linspace(math.log(0.2), math.log(10), 300))


def load(path: str) -> list[dict]:
    recs = [json.loads(l) for l in open(path, encoding="utf-8")]
    return [r for r in recs if "elem_logits" in r]     # steps the model actually scored


def softmax(z: np.ndarray, t: float) -> np.ndarray:
    z = z / t
    z = z - z.max()
    e = np.exp(z)
    return e / e.sum()


def fit_temperature(recs, key: str, gold_fn) -> float:
    """T minimising mean NLL of the gold class(es) for one head."""
    best_t, best_nll = 1.0, float("inf")
    for t in TEMPS:
        nll = 0.0
        for r in recs:
            p = softmax(np.array(r[key]), t)
            nll -= math.log(max(p[gold_fn(r)].sum(), 1e-12))
        if nll < best_nll:
            best_t, best_nll = float(t), nll
    return best_t


def confidences(recs, t_elem=1.0, t_op=1.0) -> np.ndarray:
    out = []
    for r in recs:
        pe = softmax(np.array(r["elem_logits"]), t_elem)
        po = softmax(np.array(r["op_logits"]), t_op)
        out.append(pe[r["pred_idx"]] * po.max())
    return np.array(out)


def _logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def fit_platt(conf: np.ndarray, correct: np.ndarray, steps: int = 3000, lr: float = 0.1):
    """Platt scaling on the joint event: p' = sigmoid(a * logit(p) + b), minimising log loss.
    Monotonic, so the order of steps by confidence (and the risk-coverage curve) is unchanged."""
    x, y = _logit(conf), correct
    a, b = 1.0, 0.0
    for _ in range(steps):
        p = 1 / (1 + np.exp(-(a * x + b)))
        a -= lr * float(np.mean((p - y) * x))
        b -= lr * float(np.mean(p - y))
    return a, b


def apply_platt(conf: np.ndarray, a: float, b: float) -> np.ndarray:
    return 1 / (1 + np.exp(-(a * _logit(conf) + b)))


def ece(conf: np.ndarray, correct: np.ndarray, equal_mass: bool) -> float:
    if equal_mass:
        edges = np.quantile(conf, np.linspace(0, 1, BINS + 1))
    else:
        edges = np.linspace(0, 1, BINS + 1)
    idx = np.clip(np.searchsorted(edges, conf, side="right") - 1, 0, BINS - 1)
    total = 0.0
    for b in range(BINS):
        m = idx == b
        if m.any():
            total += m.mean() * abs(correct[m].mean() - conf[m].mean())
    return float(total)


def wilson_upper(errors: int, n: int, z: float = 1.645) -> float:
    """One-sided 95% upper bound on an error rate (Wilson score interval)."""
    if n == 0:
        return 1.0
    p = errors / n
    centre = p + z * z / (2 * n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return min(1.0, (centre + spread) / (1 + z * z / n))


def risk_coverage(conf: np.ndarray, correct: np.ndarray):
    order = np.argsort(-conf)
    c, ok = conf[order], correct[order]
    n = np.arange(1, len(c) + 1)
    acc = np.cumsum(ok) / n
    aurc = float(np.mean(1 - acc))                      # area under risk-coverage (lower = better)
    return c, ok, acc, aurc


def threshold_for(conf, correct, target_error: float):
    """Lowest tau whose accepted steps have 95%-upper-bound error <= target (max coverage)."""
    c, ok, _, _ = risk_coverage(conf, correct)
    best = None
    errors = 0
    for k in range(len(c)):
        errors += 1 - ok[k]
        if k + 1 < len(c) and c[k + 1] == c[k]:
            continue                                    # tau must split between distinct values
        if wilson_upper(int(errors), k + 1) <= target_error:
            best = (float(c[k]), (k + 1) / len(c), 1 - errors / (k + 1))
    return best                                         # (tau, coverage, accuracy) or None


def report(name: str, conf: np.ndarray, correct: np.ndarray) -> dict:
    _, _, _, aurc = risk_coverage(conf, correct)
    row = {"steps": len(conf), "accuracy": float(correct.mean()), "mean_conf": float(conf.mean()),
           "ece_width": ece(conf, correct, False), "ece_mass": ece(conf, correct, True),
           "brier": float(np.mean((conf - correct) ** 2)), "aurc": aurc}
    print(f"  {name:22} acc {row['accuracy']:.3f} | mean conf {row['mean_conf']:.3f} | "
          f"ECE {row['ece_width']:.3f} (eq-mass {row['ece_mass']:.3f}) | Brier {row['brier']:.3f} | AURC {row['aurc']:.3f}")
    return row


def reliability(conf, correct, bins: int = 5):
    print("  reliability (confidence bin -> real accuracy):")
    edges = np.linspace(0, 1, bins + 1)
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf >= lo) & (conf < hi if hi < 1 else conf <= hi)
        if m.any():
            print(f"    {lo:.1f}-{hi:.1f}: {m.sum():5d} steps, accuracy {correct[m].mean():.3f}, mean conf {conf[m].mean():.3f}")


def main() -> None:
    ap = argparse.ArgumentParser(description="DOMPilot confidence calibration")
    ap.add_argument("fit", help="official_eval JSONL to fit temperatures/thresholds on (e.g. val)")
    ap.add_argument("--eval", help="another JSONL to check the fitted values on (e.g. a test split)")
    args = ap.parse_args()

    fit = load(args.fit)
    correct = np.array([r["step_ok"] for r in fit], dtype=float)
    t_elem = fit_temperature(fit, "elem_logits", lambda r: r["pos_idx"])
    t_op = fit_temperature(fit, "op_logits", lambda r: [OPS.index(r["gold"].split()[0])])
    print(f"fit set: {args.fit}  ({len(fit)} scored steps)")
    print(f"per-head temperatures: element {t_elem:.2f}, op {t_op:.2f}   (>1 = that head is over-confident)")
    raw = confidences(fit)
    a, b = fit_platt(raw, correct)
    cal = apply_platt(raw, a, b)
    print(f"joint Platt scaling: a {a:.3f}, b {b:.3f}")
    result = {"t_elem": t_elem, "t_op": t_op, "platt_a": a, "platt_b": b,
              "fit": {"raw": report("raw", raw, correct),
                      "per-head temperature": report("per-head temperature", confidences(fit, t_elem, t_op), correct),
                      "joint Platt": report("joint Platt", cal, correct)}}
    reliability(cal, correct)

    print("  act-or-defer thresholds (fit set, joint Platt):")
    result["thresholds"] = {}
    for target in (0.05, 0.10, 0.20):
        t = threshold_for(cal, correct, target)
        result["thresholds"][str(target)] = t
        if t:
            print(f"    error <= {target:.0%} (95% bound): act if conf >= {t[0]:.3f} -> covers {t[1]:.1%} of steps, accuracy {t[2]:.3f}")
        else:
            print(f"    error <= {target:.0%}: no threshold reaches it")

    if args.eval:
        ev = load(args.eval)
        ok = np.array([r["step_ok"] for r in ev], dtype=float)
        print(f"\ncheck set: {args.eval}  ({len(ev)} scored steps)")
        conf_ev = apply_platt(confidences(ev), a, b)
        result["eval"] = {"raw": report("raw", confidences(ev), ok),
                          "joint Platt": report("joint Platt", conf_ev, ok)}
        for target, t in result["thresholds"].items():
            if t:
                m = conf_ev >= t[0]
                acc = ok[m].mean() if m.any() else float("nan")
                print(f"    tau {t[0]:.3f} (target error {float(target):.0%}): covers {m.mean():.1%}, accuracy {acc:.3f}")

    out = Path(args.fit).with_name("calibration.json")
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
