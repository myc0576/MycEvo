"""Equal-ratio GCI, droplet moments and two-component flow modes."""

from cmath import sqrt as complex_sqrt
from fractions import Fraction
from math import dist, fsum, log, sqrt

from .common import checks, indexed, json_number, residual
from .linalg import dot, fit, mv, svd, transpose


def convergence(d):
    a, b, c = d["f"]
    fine, coarse = b - a, c - b
    if not fine or not coarse or not a or not b:
        return checks("degenerate_sequence", inconclusive=True)
    if (fine < 0) != (coarse < 0):
        return checks("oscillatory_sequence")
    ratio = coarse / fine
    if ratio <= 1:
        return checks("nonpositive_order")
    p = log(ratio) / log(d["r"])
    gci = 1.25 * abs(fine / a) / (ratio - 1)
    gci23 = 1.25 * abs(coarse / b) / (ratio - 1)
    m = dict(p=p, gci=gci, gci_percent=100 * gci, extrapolated=a - fine / (ratio - 1),
             asymptotic_ratio=gci23 / (ratio * gci))
    if "courant" in d:
        co = d["courant"]
        values = [co["dt_s"] * fsum(map(abs, row)) / (2 * volume)
                  for row, volume in zip(co["fluxes_m3_s"], co["volumes_m3"])]
        m.update(max_courant=max(values), cell=values.index(max(values)))
    if "mass" in d:
        mass = d["mass"]
        diff = fsum(mass["inward_kg_s"]) + mass["source_kg_s"] - mass["storage_kg_s"]
        m["mass_residual_kg_s"] = diff
        if abs(diff) > mass["atol_kg_s"]:
            return checks("mass_nonclosure", **m)
    return checks(**m)


def spray_d32(d):
    # The public units are decimal powers of ten. Use the round-trip JSON
    # spelling so a change of SI prefix cannot introduce a binary scale error.
    second = third = Fraction(0)
    for diameter, weight in zip(d["diameters"], d["weights"], strict=True):
        x, n = Fraction(str(diameter)), Fraction(str(weight))
        if d["basis"] == "volume":
            n /= x**3
        second += n * x**2
        third += n * x**3
    return third / second


def spray(d):
    d32 = spray_d32(d)
    unit = d["diameter_unit"]
    metres = d32 / {"um": 1000000, "mm": 1000, "m": 1}[unit]
    m = dict(d32=json_number(d32), d32_m=json_number(metres))
    if "phase" in d:
        phase = d["phase"]
        rho, mu = phase["rho_l"], phase["mu_l"]
        sigma, length = phase["sigma_n_m"], phase["length_m"]
        m.update(we_g=phase["rho_g"] * phase["relative_m_s"]**2 * length / sigma,
                 oh_l=mu / sqrt(rho * sigma * length),
                 re_l=rho * phase["liquid_m_s"] * length / mu)
    return residual("moment_error", abs(d32 - Fraction(str(d["reported_d32"]))), Fraction(str(d["atol"])), unit,
                    "moment_mismatch", **m)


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
