"""Static force, oriented tetrahedra and constrained linear elastic modes."""

from itertools import combinations
from math import acos, degrees, dist, fsum, hypot

from .common import checks, indexed, residual
from .linalg import dot, generalized, mv


def forces(d):
    return residual("residual_n", abs(fsum(d["forces_n"])), d["atol_n"], "N", "force_nonclosure")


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
