#!/usr/bin/env python3
"""Offline tomography-adjoint-audit check. Portable kernel from MycEvo methods/inverse.py."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from dataclasses import dataclass
from math import copysign, dist, fsum, hypot
from random import Random

SKILL = "tomography-adjoint-audit"
TOOL = "inverse.tomography_adjoint"
VERSION = "1.0.0"
SCOPE = 'Real matrices, positive diagonal weights, seeded probes and nonnegative fields. Optional BYO PyLops or DeepInverse.'
LIMIT = 'Finite probes and a numerical rank threshold cannot establish uniqueness under other priors.'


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


def checks(code=None, *, inconclusive=False, **metrics):
    """A composite claim fails if any component violates its own bound."""
    return residual("violations", int(bool(code) and not inconclusive), 0, "1",
                    code, inconclusive=inconclusive, **metrics)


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


def require(condition: bool) -> None:
    if not condition:
        raise ValueError("invalid_input")


def _same(*vectors):
    require(len({len(v) for v in vectors}) == 1)


def _matrix(matrix, rows, cols):
    require(len(matrix) == rows and all(len(row) == cols for row in matrix))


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


def validate_inputs(d):
    require(type(d) is dict)
    require(d.keys() == set("a adjoint domain_weights range_weights claim atol".split()))
    require(type(d["a"]) is list and 1 <= len(d["a"]) <= 6)
    for item in d["a"]:
        require(type(item) is list and 1 <= len(item) <= 6)
        for v in item:
            require(type(v) in (int, float))
    require(type(d["adjoint"]) is list and 1 <= len(d["adjoint"]) <= 6)
    for item in d["adjoint"]:
        require(type(item) is list and 1 <= len(item) <= 6)
        for v in item:
            require(type(v) in (int, float))
    require(type(d["domain_weights"]) is list and 1 <= len(d["domain_weights"]) <= 6)
    for item in d["domain_weights"]:
        require(type(item) in (int, float) and item > 0)
    require(type(d["range_weights"]) is list and 1 <= len(d["range_weights"]) <= 6)
    for item in d["range_weights"]:
        require(type(item) in (int, float) and item > 0)
    require(type(d["claim"]) is str and d["claim"] in ('adjoint', 'unique'))
    require(type(d["atol"]) in (int, float) and d["atol"] >= 0)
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
    observation = tomography(inputs)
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
