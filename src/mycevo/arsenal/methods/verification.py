"""Finite full-factorial sensitivity and minimization of frozen solver reports."""

from hashlib import sha256
from math import fsum
from statistics import fmean, pstdev, pvariance

from ..contracts import canonical
from .common import checks, indexed


def sensitivity(d):
    y, labels = d["outputs"], d["labels"]
    if "terms" in d:
        terms = d["terms"]
        if any(t["dimensions"] != terms[0]["dimensions"] for t in terms):
            return checks("dimension_mismatch")
        for j, expected in enumerate(y):
            actual = fsum(t["scale"] * t["values"][j] for t in terms)
            if abs(actual - expected) > d["atol"]:
                return checks("scale_mismatch")
    # Preserve small differences before taking any conditional means.
    y = [v - y[0] for v in y]
    variance = pvariance(y)
    if not variance:
        return checks("constant_output", variance=variance, inconclusive=True)
    first, total, mu, sigma = [], [], [], []
    for i in range(len(labels)):
        bit = 1 << (len(labels) - i - 1)
        pairs = [(a, y[j | bit]) for j, a in enumerate(y) if not j & bit]
        effects = [b - a for a, b in pairs]
        # Binary factors have equal weights. The conditional variance within
        # each pair is (b-a)²/4, avoiding subtraction from a nearly equal 1.
        first.append((fsum(effects) / len(effects))**2 / (4 * variance))
        total.append(fsum(v**2 for v in effects) / len(effects) / (4 * variance))
        if not (0 <= first[-1] <= 1 and 0 <= total[-1] <= 1):
            return checks("index_out_of_range", inconclusive=True, variance=variance)
        mu.append(fmean(map(abs, effects)))
        sigma.append(pstdev(effects))
    error = max(abs(a - b) for a, b in zip(first, d["expected_first"]))
    return checks("sensitivity_order_mismatch" if error > d["atol"] else None,
                  max_error=error, variance=variance, **indexed("first", first),
                  **indexed("total", total), **indexed("mu_star", mu), **indexed("sigma", sigma))


def pareto(d):
    runs = d["runs"]
    rows = {r["label"]: r["objectives"] for r in runs}
    m = dict(run_count=len(rows))
    if "sha256:" + sha256(canonical(rows)).hexdigest() != d["digest"]:
        return checks("evidence_digest_mismatch", **m)
    keys = ("problem", "reference", "hardware", "budget", "tolerance", "units")
    if any(r["status"] != "ok" or r["units"] != "error,s,bytes" or
           any(r[k] != runs[0][k] for k in keys) for r in runs):
        return checks("incomparable_runs", **m)

    def dominates(a, b):
        return rows[a] != rows[b] and all(x <= y for x, y in zip(rows[a], rows[b]))

    labels = sorted(rows)
    pairs = [(a, b) for a in labels for b in labels if dominates(a, b)]
    front = sorted(set(labels) - {b for _, b in pairs})
    m.update(front=",".join(front), dominance_pairs=",".join(f"{a}>{b}" for a, b in pairs))
    if front != sorted(d["claimed_front"]):
        return checks("front_mismatch", **m)
    if "winner" in d:
        for rival in labels:
            if rival != d["winner"] and not dominates(d["winner"], rival):
                return checks("dominance_counterexample", counterexample=rival, **m)
    return checks(**m)
