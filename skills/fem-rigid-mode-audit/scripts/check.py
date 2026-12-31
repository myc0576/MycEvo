#!/usr/bin/env python3
"""Offline fem-rigid-mode-audit check. Portable kernel from MycEvo methods/mechanics.py."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from dataclasses import dataclass
from math import copysign, dist, fsum, hypot, sqrt

SKILL = "fem-rigid-mode-audit"
TOOL = "mechanics.fem_rigid_mode"
VERSION = "1.0.0"
SCOPE = 'Real symmetric stiffness in N/m, SPD mass in kg, fixed zero-based DOFs. Optional rigid basis rows and BYO DOLFINx or openPASO.'
LIMIT = 'A free rigid mode may be physical. Contact and nonlinear constraints require separate study.'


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


def mm(a, b):
    return [mv(transpose(b), row) for row in a]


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


def symmetric_eigen(a):
    """Two-sided rotations for a real symmetric matrix, ascending spectrum."""
    a = [row.copy() for row in a]
    n = len(a)
    vectors = eye(n)
    if n == 1:
        return [(a[0][0], vectors[0])]
    scale = max(abs(x) for row in a for x in row)
    pairs = [(i, j) for i in range(n) for j in range(i + 1, n)]
    for _ in range(80 * n * n):
        i, j = max(pairs, key=lambda p: abs(a[p[0]][p[1]]))
        if abs(a[i][j]) <= scale * 1e-15:
            break
        c, s = _rotation(a[i][i], a[j][j], a[i][j])
        _rotate(a, i, j, c, s)
        a = transpose(a)
        _rotate(a, i, j, c, s)
        _rotate(vectors, i, j, c, s)
        a[i][j] = a[j][i] = 0.0
    else:
        raise ValueError("invalid_input")
    return sorted((a[i][i], vectors[i]) for i in range(n))


def cholesky(a):
    if not a or any(len(row) != len(a) for row in a) or a != transpose(a):
        raise ValueError("invalid_input")
    # Compare the pivot before sqrt, independently of the physics tolerance.
    floor = max(1e-12 * max(row[i] for i, row in enumerate(a)), 1e-15)
    lower = [[0.0] * len(a) for _ in a]
    for i, row in enumerate(a):
        for j in range(i + 1):
            d = row[j] - dot(lower[i][:j], lower[j][:j])
            if i == j and not d > floor:
                raise ValueError("invalid_input")
            lower[i][j] = sqrt(d) if i == j else d / lower[j][j]
    return lower


def lower_solve(lower, b):
    x = []
    for i, row in enumerate(lower):
        x.append((b[i] - dot(row[:i], x)) / row[i])
    return x


def generalized(k, m):
    lower = cholesky(m)
    inverse_t = [lower_solve(lower, e) for e in eye(len(k))]
    reduced = mm(mm(transpose(inverse_t), k), inverse_t)
    return [(value, mv(inverse_t, v)) for value, v in symmetric_eigen(reduced)]


def require(condition: bool) -> None:
    if not condition:
        raise ValueError("invalid_input")


def _same(*vectors):
    require(len({len(v) for v in vectors}) == 1)


def _matrix(matrix, rows, cols):
    require(len(matrix) == rows and all(len(row) == cols for row in matrix))


def _diff(x, y):
    return [a - b for a, b in zip(x, y)]


def rigid_mode(d):
    k, mass, f, tol = d["k"], d["m"], d["load_n"], d["atol"]
    modes = generalized(k, mass)
    free = [i for i in range(len(f)) if i not in d["fixed"]]
    orth = max(abs(dot(x, mv(mass, y)) - (i == j))
               for i, (_, x) in enumerate(modes) for j, (_, y) in enumerate(modes))
    error = max(dist(mv(k, x), [value * y for y in mv(mass, x)]) for value, x in modes)
    m = dict(zero_modes=sum(abs(value) <= tol for value, _ in modes),
             orthogonality=orth, eigen_error=error,
             **indexed("eigenvalue", [value for value, _ in modes]))
    if "rigid_basis" in d:
        for i, v in enumerate(d["rigid_basis"]):
            if not any(v):
                return checks("zero_probe", inconclusive=True, **m)
            m[f"rigid_error_{i}"] = hypot(*mv(k, v)) / hypot(*v)
            if m[f"rigid_error_{i}"] > tol:
                return checks("rigid_basis_mismatch", **m)
    u = [0.0] * len(f)
    if free:
        def block(matrix):
            return [[matrix[i][j] for j in free] for i in free]

        reduced = generalized(block(k), block(mass))
        m["constrained_min"] = reduced[0][0]
        if reduced[0][0] <= tol:
            return checks("unstable_stiffness" if reduced[0][0] < -tol else "unconstrained_mode", **m)
        # Modal expansion on the M-normalized constrained eigenbasis.
        loads = [f[j] for j in free]
        for i, j in enumerate(free):
            u[j] = fsum(x[i] * dot(x, loads) / value for value, x in reduced)
    reaction = _diff(mv(k, u), f)
    balance = max((abs(reaction[i]) for i in free), default=0)
    m.update(equilibrium_error=balance, **indexed("displacement_m", u), **indexed("reaction_n", reaction))
    if max(orth, error, balance) > tol:
        return checks("numerical_residual", inconclusive=True, **m)
    return checks(**m)


def validate_inputs(d):
    require(type(d) is dict)
    require(set("k m load_n fixed atol".split()) <= d.keys())
    require(d.keys() <= set("k m load_n fixed atol rigid_basis".split()))
    require(type(d["k"]) is list and 1 <= len(d["k"]) <= 6)
    for item in d["k"]:
        require(type(item) is list and 1 <= len(item) <= 6)
        for v in item:
            require(type(v) in (int, float))
    require(type(d["m"]) is list and 1 <= len(d["m"]) <= 6)
    for item in d["m"]:
        require(type(item) is list and 1 <= len(item) <= 6)
        for v in item:
            require(type(v) in (int, float))
    require(type(d["load_n"]) is list and 1 <= len(d["load_n"]) <= 6)
    for item in d["load_n"]:
        require(type(item) in (int, float))
    require(type(d["fixed"]) is list and 0 <= len(d["fixed"]) <= 6)
    for item in d["fixed"]:
        require(type(item) is int and item >= 0 and item <= 63)
    require(len(d["fixed"]) == len(set(d["fixed"])))
    require(type(d["atol"]) in (int, float) and d["atol"] >= 0)
    if "rigid_basis" in d:
        require(type(d["rigid_basis"]) is list and 1 <= len(d["rigid_basis"]) <= 6)
        for v in d["rigid_basis"]:
            require(type(v) is list and 1 <= len(v) <= 6)
            for z in v:
                require(type(z) in (int, float))
    n = len(d['load_n'])
    for matrix in (d['k'], d['m']):
        _matrix(matrix, n, n)
        require(matrix == transpose(matrix))
    cholesky(d['m'])
    require(all((type(i) is int and i < n for i in d['fixed'])))
    _same(d['load_n'], *d.get('rigid_basis', []))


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
    observation = rigid_mode(inputs)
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
    units = {
        "displacement_m": 'm',
        "reaction_n": 'N',
        "equilibrium_error": 'N',
        "eigenvalue": 's^-2',
        "constrained_min": 's^-2',
        "rigid_error": 'N/m',
        "eigen_error": 'N/kg^0.5',
    }
    evidence = [{"metric": key, "value": value, "source_ref": source,
                 "unit": units.get(key, units.get(key.rsplit("_", 1)[0], "1"))}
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
