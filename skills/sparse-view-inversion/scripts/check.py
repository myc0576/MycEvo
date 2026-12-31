#!/usr/bin/env python3
"""Offline sparse-view-inversion check. Portable kernel from MycEvo methods/inverse.py."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from dataclasses import dataclass
from fractions import Fraction
from math import copysign, dist, fsum, hypot

SKILL = "sparse-view-inversion"
TOOL = "inverse.sparse_inversion"
VERSION = "1.0.0"
SCOPE = 'Real small matrices with an L2 noise radius. Optional held-out view and BYO DeepInverse, PyLops or Mitsuba.'
LIMIT = 'Calibration, noise correlation, scattering and identifiability remain open.'


@dataclass(frozen=True)
class Observation:
    metric: str
    threshold: float
    unit: str
    metrics: dict
    inconclusive: bool = False

    @property
    def value(self):
        return self.metrics[self.metric]


def residual(name, value, threshold, unit, code, *, inconclusive=False, **metrics):
    return Observation(name, threshold, unit,
                       {name: value, "code": code if inconclusive or value > threshold else "ok", **metrics},
                       inconclusive)


def indexed(name, values):
    return {f"{name}_{i}": value for i, value in enumerate(values)}


def dot(x, y):
    return fsum(a * b for a, b in zip(x, y, strict=True))


def transpose(a):
    return [list(row) for row in zip(*a, strict=True)]


def mv(a, x):
    return [dot(row, x) for row in a]


def eye(n):
    return [[float(i == j) for j in range(n)] for i in range(n)]


def _rotation(a, b, cross):
    tau = (b - a) / (2 * cross)
    t = copysign(1.0, tau) / (abs(tau) + hypot(1, tau))
    c = 1 / hypot(1, t)
    return c, t * c


def _rotate(rows, i, j, c, s):
    for k, (x, y) in enumerate(zip(rows[i], rows[j])):
        rows[i][k], rows[j][k] = c * x - s * y, s * x + c * y


def svd(a):
    """Return (singular value, A v, v) in decreasing order, including null vectors."""
    cols = transpose(a)
    vectors = eye(len(cols))
    scale = max(hypot(*col) for col in cols)
    for _ in range(80):
        changed = False
        for i, x in enumerate(cols):
            for j in range(i + 1, len(cols)):
                y = cols[j]
                u, v = hypot(*x), hypot(*y)
                cross = dot(x, y)
                if min(u, v) <= scale * 1e-15 or abs(cross) <= 1e-15 * u * v:
                    continue
                c, s = _rotation(dot(x, x), dot(y, y), cross)
                _rotate(cols, i, j, c, s)
                _rotate(vectors, i, j, c, s)
                changed = True
        if not changed:
            break
    else:
        raise ValueError("invalid_input")
    return sorted(((hypot(*x), x, v) for x, v in zip(cols, vectors)),
                  key=lambda mode: -mode[0])


def fit(modes, b, penalty=0):
    cutoff = modes[0][0] * 1e-12
    return [fsum(dot(av, b) * v[i] / (sigma * sigma + penalty)
                 for sigma, av, v in modes if sigma > cutoff or penalty)
            for i in range(len(modes))]


def require(condition: bool) -> None:
    if not condition:
        raise ValueError("invalid_input")


def _same(*vectors):
    require(len({len(v) for v in vectors}) == 1)


def _matrix(matrix, rows, cols):
    require(len(matrix) == rows and all(len(row) == cols for row in matrix))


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


def validate_inputs(d):
    require(type(d) is dict)
    require(set("a b delta".split()) <= d.keys())
    require(d.keys() <= set("a b delta holdout".split()))
    require(type(d["a"]) is list and 1 <= len(d["a"]) <= 6)
    for item in d["a"]:
        require(type(item) is list and 1 <= len(item) <= 6)
        for v in item:
            require(type(v) in (int, float))
    require(type(d["b"]) is list and 1 <= len(d["b"]) <= 6)
    for item in d["b"]:
        require(type(item) in (int, float))
    require(type(d["delta"]) in (int, float) and d["delta"] >= 0)
    if "holdout" in d:
        require(type(d["holdout"]) is dict)
        require(d["holdout"].keys() == set("row observed".split()))
        require(type(d["holdout"]["row"]) is list and 1 <= len(d["holdout"]["row"]) <= 6)
        for v in d["holdout"]["row"]:
            require(type(v) in (int, float))
        require(type(d["holdout"]["observed"]) in (int, float))
    m, n = (len(d['a']), len(d['a'][0]))
    _matrix(d['a'], m, n)
    if 'adjoint' in d:
        _matrix(d['adjoint'], n, m)
        _same(d['a'][0], d.get('x', d.get('domain_weights')))
        _same(d['a'], d.get('y', d.get('range_weights')))
    else:
        _same(d['a'], d['b'])
        if 'holdout' in d:
            _same(d['a'][0], d['holdout']['row'])


def digest(value):
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False,
                         sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def unique(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs))
    return data


class InvalidInput(ValueError):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        print(json.dumps({"skill_id": SKILL, "tool_id": TOOL, "finding": "not_evaluated",
                          "status": "blocked", "code": "invalid_input"}))
        self.exit(2)


def service_run(inputs):
    try:
        from mycevo.arsenal.service import invoke
    except ModuleNotFoundError as error:
        if error.name in {"mycevo", "mycevo.arsenal", "mycevo.arsenal.service"}:
            return None
        raise
    response = invoke("run", {"tool_id": TOOL, "inputs": inputs}, workspace=Path.cwd())
    if not response["ok"]:
        if response["code"] == "invalid_input":
            raise InvalidInput
        raise RuntimeError("service failed")
    receipt = response["data"]
    if (receipt["execution"] != "executed_unverified" or receipt["review"] != "pending_review"
            or receipt["tool_id"] != TOOL or not receipt["evidence_refs"]):
        raise RuntimeError("invalid receipt")
    return receipt


def audit(inputs):
    receipt = service_run(inputs)
    # Recompute the evidence locally, including after a successful service call.
    observation = inversion(inputs)
    metrics = observation.metrics
    if observation.inconclusive:
        finding = "inconclusive"
    elif observation.value > observation.threshold:
        finding = "contradicted"
    else:
        finding = "consistent_on_tests"
    claim = digest({"tool_id": TOOL, "tool_version": VERSION, "scope": SCOPE,
                    "input_digest": digest(inputs)})
    if receipt and (receipt["finding"] != finding or receipt["claim_id"] != claim):
        raise RuntimeError("service and local check disagree")
    defect = finding == "contradicted"
    source = digest(inputs)
    evidence = [{"metric": key, "value": value, "source_ref": source,
                 "unit": "1"}
                for key, value in metrics.items() if key != "code"]
    result = {
        "skill_id": SKILL, "tool_id": TOOL, "claim_id": claim,
        "status": "executed_unverified", "review": "pending_review", "finding": finding,
        "backend": "service" if receipt else "standalone", "Evidence": evidence,
        "Unknowns": [{"item": LIMIT, "scope": SCOPE}],
        "Falsification": [{"observed": defect, "code": metrics["code"],
                           "metric": observation.metric, "threshold": observation.threshold,
                           "unit": observation.unit, "value": observation.value}],
    }
    if receipt:
        result.update(run_id=receipt["run_id"], evidence_refs=receipt["evidence_refs"])
    return result, {"consistent_on_tests": 0, "contradicted": 3, "inconclusive": 2}[finding]


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path)
    source.add_argument("--demo", choices=("good", "bad"))
    parser.add_argument("--engine", default="builtin", help="external engines are plan-only")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = {"skill_id": SKILL, "tool_id": TOOL, "finding": "not_evaluated"}
    if args.engine != "builtin":
        result.update(status="blocked", code="engine_unavailable")
        print(json.dumps(result))
        return 4
    try:
        path = args.input or Path(__file__).resolve().parents[1] / "assets" / (args.demo + ".json")
        with path.open("rb") as stream:
            raw = stream.read(65537)
        require(len(raw) <= 65536)
        inputs = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        validate_inputs(inputs)
        digest(inputs)
    except (OSError, ValueError, TypeError, ArithmeticError, RecursionError):
        print(json.dumps(dict(result, status="blocked", code="invalid_input")))
        return 2
    try:
        report, exit_code = audit(inputs)
        print(json.dumps(report, allow_nan=False, indent=None if args.json else 2))
        return exit_code
    except InvalidInput:
        print(json.dumps(dict(result, status="blocked", code="invalid_input")))
        return 2
    except Exception:
        print(json.dumps(dict(result, status="failed", code="execution_error")))
        return 5


if __name__ == "__main__":
    sys.exit(main())
