#!/usr/bin/env python3
"""Offline cad-mesh-quality check. Portable kernel from MycEvo methods/mechanics.py."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from dataclasses import dataclass
from itertools import combinations
from math import acos, degrees, dist, fsum, hypot

SKILL = "cad-mesh-quality"
TOOL = "mechanics.cad_mesh_quality"
VERSION = "1.0.0"
SCOPE = 'Zero-based connectivity and a single length unit. Optional BYO CadQuery, FreeCAD or Gmsh.'
LIMIT = 'Linear determinants cannot rule out higher-order inversion or contact problems.'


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


def require(condition: bool) -> None:
    if not condition:
        raise ValueError("invalid_input")


def _diff(x, y):
    return [a - b for a, b in zip(x, y)]


def _cross(a, b):
    return [a[i - 2] * b[i - 1] - a[i - 1] * b[i - 2] for i in range(3)]


def mesh(d):
    points = d["points"]
    faces, centers, determinants, ratios = {}, [], [], []
    seen, geometry = set(), set()
    for i, cell in enumerate(d["cells"]):
        key = tuple(sorted(cell))
        nodes = [points[j] for j in cell]
        # Python compares int and float coordinates by value without rounding
        # distinct large integer coordinates to the same binary64 number.
        vertices = tuple(sorted(map(tuple, nodes)))
        if key in seen or vertices in geometry:
            return checks("duplicate_element", worst_cell=i)
        seen.add(key)
        geometry.add(vertices)
        a, b, c = [_diff(v, nodes[0]) for v in nodes[1:]]
        determinants.append(dot(a, _cross(b, c)))
        edges = [dist(u, v) for u, v in combinations(nodes, 2)]
        ratios.append(max(edges) / min(edges) if min(edges) else None)
        centers.append([fsum(axis) / 4 for axis in zip(*nodes)])
        for face in combinations(key, 3):
            faces.setdefault(face, []).append(i)
    angles = {}
    for i, (face, cells) in enumerate(faces.items()):
        if len(cells) != 2:
            continue
        x, y, z = [points[j] for j in face]
        normal = _cross(_diff(y, x), _diff(z, x))
        line = _diff(centers[cells[0]], centers[cells[1]])
        denominator = hypot(*normal) * hypot(*line)
        if denominator:
            angles[i] = degrees(acos(min(1, abs(dot(normal, line)) / denominator)))
    worst = determinants.index(min(determinants))
    volume = fsum(determinants) / 6
    scale = {"m": 1, "cm": 1e-2, "mm": 1e-3}[d["length_unit"]]
    m = dict(det_j=min(determinants), volume=volume, volume_m3=volume * scale**3,
             worst_cell=worst, edge_ratio=max(ratios) if None not in ratios else None,
             max_angle_deg=max(angles.values(), default=None),
             worst_face=max(angles, key=angles.get) if angles else None,
             **indexed("det_j", determinants), **{f"angle_deg_{i}": a for i, a in angles.items()})
    if min(determinants) <= 0:
        return checks("inverted_element", **m)
    if any(len(ids) > 2 for ids in faces.values()):
        return checks("nonmanifold_face", **m)
    if "volume_check" in d:
        check = d["volume_check"]
        m["volume_error_m3"] = abs(m["volume_m3"] - check["expected_m3"])
        if m["volume_error_m3"] > check["atol_m3"]:
            return checks("volume_mismatch", **m)
    return checks(**m)


def validate_inputs(d):
    require(type(d) is dict)
    require(set("points cells length_unit".split()) <= d.keys())
    require(d.keys() <= set("points cells length_unit volume_check".split()))
    require(type(d["points"]) is list and 4 <= len(d["points"]) <= 64)
    for item in d["points"]:
        require(type(item) is list and 3 <= len(item) <= 3)
        for v in item:
            require(type(v) in (int, float))
    require(type(d["cells"]) is list and 1 <= len(d["cells"]) <= 64)
    for item in d["cells"]:
        require(type(item) is list and 4 <= len(item) <= 4)
        for v in item:
            require(type(v) is int and v >= 0 and v <= 63)
        require(len(item) == len(set(item)))
    require(type(d["length_unit"]) is str and d["length_unit"] in ('m', 'mm', 'cm'))
    if "volume_check" in d:
        require(type(d["volume_check"]) is dict)
        require(d["volume_check"].keys() == set("expected_m3 atol_m3".split()))
        require(type(d["volume_check"]["expected_m3"]) in (int, float) and d["volume_check"]["expected_m3"] > 0)
        require(type(d["volume_check"]["atol_m3"]) in (int, float) and d["volume_check"]["atol_m3"] >= 0)
    for cell in d['cells']:
        require(all((type(i) is int and i < len(d['points']) for i in cell)))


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
    observation = mesh(inputs)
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
        "volume": inputs["length_unit"] + "^3",
        "det_j": inputs["length_unit"] + "^3",
        "volume_m3": 'm3',
        "volume_error_m3": 'm3',
        "max_angle_deg": 'deg',
        "angle_deg": 'deg',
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
