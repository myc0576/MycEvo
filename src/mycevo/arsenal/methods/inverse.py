"""Small real inverse operators with explicit numerical witnesses."""

from fractions import Fraction
from math import dist, hypot
from random import Random

from .common import checks, indexed, residual
from .linalg import dot, fit, mv, svd


def adjoint(d):
    x, y = d["x"], d["y"]
    lhs, rhs = dot(mv(d["a"], x), y), dot(x, mv(d["adjoint"], y))
    zero = not any(x) or not any(y)
    return residual("dot_error", abs(lhs - rhs), d["atol"], "1",
                    "zero_probe" if zero else "adjoint_mismatch", inconclusive=zero,
                    lhs=lhs, rhs=rhs)


def tomography(d):
    a, b = d["a"], d["adjoint"]
    wx, wy = d["domain_weights"], d["range_weights"]
    rng = Random(653)
    gaps = []
    for _ in range(8):
        x = [rng.uniform(-1, 1) for _ in wx]
        y = [rng.uniform(-1, 1) for _ in wy]
        left = dot(mv(a, x), [v * w for v, w in zip(y, wy)])
        right = dot([v * w for v, w in zip(x, wx)], mv(b, y))
        gaps.append(abs(left - right))
    modes = svd(a)
    cutoff = modes[0][0] * 1e-12
    rank = sum(s > cutoff for s, _, _ in modes)
    m = dict(rank=rank, rank_threshold=cutoff, dot_error=max(gaps),
             **indexed("singular_value", [s for s, _, _ in modes]))
    code = "adjoint_mismatch" if max(gaps) > d["atol"] else None
    if rank < len(wx):
        v = modes[-1][2]
        scale = max(map(abs, v))
        if next(x for x in v if abs(x) > 1e-12) < 0:
            scale = -scale
        plus = [1 + 0.5 * x / scale for x in v]
        minus = [1 - 0.5 * x / scale for x in v]
        gap = dist(mv(a, plus), mv(a, minus))
        m.update(distance=dist(plus, minus), projection_gap=gap,
                 **indexed("plus", plus), **indexed("minus", minus))
        if d["claim"] == "unique" and not code:
            if gap > d["atol"]:
                return checks("unresolved_rank", inconclusive=True, **m)
            code = "nonunique_witness"
    return checks(code, **m)


def _left_residual(a, b):
    """Project out the column span exactly for the bounded (at most 6x6) input.

    Keeping rational arithmetic through projection prevents SVD roundoff
    from rejecting an exact fit at delta=0 or a residual exactly at delta.
    """
    basis = []

    def orthogonal(values):
        v = list(map(Fraction, values))
        for u, norm_sq in basis:
            scale = sum(x * y for x, y in zip(v, u)) / norm_sq
            v = [x - scale * y for x, y in zip(v, u)]
        return v

    for column in zip(*a):
        v = orthogonal(column)
        if any(v):
            basis.append((v, sum(x * x for x in v)))
    return list(map(float, orthogonal(b))), len(basis)


def inversion(d):
    a, b = d["a"], d["b"]
    modes = svd(a)
    m = dict(rank=sum(s > modes[0][0] * 1e-12 for s, _, _ in modes))
    left, exact_rank = _left_residual(a, b)
    for i, penalty in enumerate((0, 1e-4, 1e-2, 1)):
        # SVD filter for least squares augmented by sqrt(penalty) * I.
        x = fit(modes, b, penalty)
        projection = mv(a, x)
        m[f"lambda_value_{i}"] = penalty
        m[f"residual_{i}"] = dist(projection, b)
        m[f"solution_norm_{i}"] = hypot(*x)
        if i == 0:
            m.update(indexed("left_residual", left))
            if exact_rank == m["rank"]:
                m["residual_0"] = hypot(*left)
        if "holdout" in d:
            h = d["holdout"]
            m[f"holdout_error_{i}"] = abs(dot(h["row"], x) - h["observed"])
    unresolved = exact_rank != m["rank"] and hypot(*left) <= d["delta"] < m["residual_0"]
    return residual("min_residual", hypot(*left), d["delta"], "1",
                    "unresolved_rank" if unresolved else "model_incompatible",
                    inconclusive=unresolved, **m)
