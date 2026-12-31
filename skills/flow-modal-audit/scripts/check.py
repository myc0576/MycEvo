#!/usr/bin/env python3
"""Offline flow-modal-audit check. Portable kernel from MycEvo methods/fluids.py."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from cmath import sqrt as complex_sqrt
from dataclasses import dataclass
from math import copysign, dist, fsum, hypot, isclose, sqrt

SKILL = "flow-modal-audit"
TOOL = "fluids.modal_audit"
VERSION = "1.0.0"
SCOPE = 'Equal time steps. Rows are snapshots, area weights act on columns. Fit centered valid training pairs and reserve the last valid pair. Optional BYO OpenPIV.'
LIMIT = 'Sampling aliasing and unobserved spatial dynamics remain unresolved.'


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


def modal(d):
    pairs = [(x, y) for x, y, valid in zip(d["snapshots"], d["targets"], d["valid"]) if valid]
    if len(pairs) < 3:
        return residual("max_error", 0, d["atol"], "1", "insufficient_pairs", inconclusive=True)
    xs, ys = zip(*pairs)
    weights = d["area_weights"]
    center = [fsum(axis) / len(xs) for axis in transpose(xs)]

    def weighted(rows):
        return [[(v - mean) * sqrt(w) for v, mean, w in zip(row, center, weights)] for row in rows]

    x, y = weighted(xs), weighted(ys)
    modes = svd(x)
    energy = fsum(s**2 for s, _, _ in modes)
    if not energy:
        return residual("max_error", 0, d["atol"], "1", "zero_energy", inconclusive=True)
    spatial = [[z / sqrt(w) for z, w in zip(v, weights)] for _, _, v in modes]
    orth = max(abs(fsum(w * a * b for w, a, b in zip(weights, u, v)) - (i == j))
               for i, u in enumerate(spatial) for j, v in enumerate(spatial))
    train = svd(x[:-1])
    operator = [fit(train, column) for column in transpose(y[:-1])]
    (a, b), (c, e) = operator
    root = complex_sqrt((a - e)**2 + 4 * b * c)
    eigenvalues = [(a + e + sign * root) / 2 for sign in (1, -1)]
    errors = [dist(mv(operator, row), target) for row, target in zip(x, y)]
    return residual("max_error", max(orth, *errors), d["atol"], "1", "snapshot_mismatch",
                    orthogonality=orth, masked_fraction=1 - len(x) / len(d["valid"]),
                    prediction_error=errors[-1], fit_error=max(errors[:-1]),
                    rank=sum(s > train[0][0] * 1e-12 for s, _, _ in train),
                    **indexed("energy_fraction", [s**2 / energy for s, _, _ in modes]),
                    **indexed("eigen_real", [v.real for v in eigenvalues]),
                    **indexed("eigen_imag", [v.imag for v in eigenvalues]))


def validate_inputs(d):
    require(type(d) is dict)
    require(d.keys() == set("time_s snapshots targets area_weights valid atol".split()))
    require(type(d["time_s"]) is list and 3 <= len(d["time_s"]) <= 64)
    for item in d["time_s"]:
        require(type(item) in (int, float))
    require(type(d["snapshots"]) is list and 3 <= len(d["snapshots"]) <= 64)
    for item in d["snapshots"]:
        require(type(item) is list and 2 <= len(item) <= 2)
        for v in item:
            require(type(v) in (int, float))
    require(type(d["targets"]) is list and 3 <= len(d["targets"]) <= 64)
    for item in d["targets"]:
        require(type(item) is list and 2 <= len(item) <= 2)
        for v in item:
            require(type(v) in (int, float))
    require(type(d["area_weights"]) is list and 2 <= len(d["area_weights"]) <= 2)
    for item in d["area_weights"]:
        require(type(item) in (int, float) and item > 0)
    require(type(d["valid"]) is list and 3 <= len(d["valid"]) <= 64)
    for item in d["valid"]:
        require(type(item) is int and item in (0, 1))
    require(type(d["atol"]) in (int, float) and d["atol"] >= 0)
    t = d['time_s']
    _same(t, d['snapshots'], d['targets'], d['valid'])
    require(t[1] > t[0] and all((isclose(v - u, t[1] - t[0]) for u, v in zip(t, t[1:]))))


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
    observation = modal(inputs)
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
