"""Fixed worker for -IS. Read only the selected venv, never process .pth files."""

import sys

sys.dont_write_bytecode = True

import hashlib
import json
from importlib.metadata import version
from pathlib import Path


def deepinv(d):
    from deepinv.physics import LinearPhysics
    import torch

    a, adj, x, y = [torch.tensor(d[k], dtype=torch.float64) for k in ("a", "adjoint", "x", "y")]
    op = LinearPhysics(A=lambda v: a @ v, A_adjoint=lambda v: adj @ v)
    z = torch.zeros_like(x)
    step = 1 / max(1., float(a.square().sum()))
    for _ in range(8):
        z = torch.clamp(z + step * op.A_adjoint(y - op.A(z)), min=0)
    return dict(lhs=float(op.A(x) @ y), rhs=float(x @ op.A_adjoint(y)),
                initial=float(y.norm()), final=float((y - op.A(z)).norm()), minimum=float(z.min()))


def mitsuba(d):
    import mitsuba as mi

    medium = mi.load_dict({"type": "homogeneous", "sigma_t": float(d["tau"]), "albedo": 0.0})
    sampler = mi.load_dict({"type": "independent", "sample_count": 32768})
    sampler.seed(719)
    ray = mi.Ray3f(mi.Point3f(0), mi.Vector3f(0, 0, 1))
    # Unit slab. With zero albedo every collision before exit absorbs the photon.
    escaped = sum(medium.sample_interaction(ray, sampler.next_1d(), 0, True).t >= 1
                  for _ in range(32768))
    return dict(escaped=escaped)


def coolprop(d):
    from CoolProp.CoolProp import PropsSI

    p, t, fluid = d["pressure_pa"], d["temperature_k"], d["fluid"]
    h = PropsSI("H", "P", p, "T", t, fluid)
    s = PropsSI("S", "P", p, "T", t, fluid)
    return dict(h_j_kg=h, s_j_kg_k=s, recovered_k=PropsSI("T", "P", p, "H", h, fluid),
                recovered_s=PropsSI("S", "P", p, "H", h, fluid))


def cantera(d):
    import cantera as ct

    gas = ct.Solution("gri30.yaml")
    gas.TP = d["temperature_k"], d["pressure_pa"]
    gas.set_equivalence_ratio(d["phi"], "CH4", "O2:1,N2:3.76")
    result = {}
    for phase in ("initial", "final"):
        if phase == "final":
            gas.equilibrate("HP")
        result[phase + "_h"] = gas.enthalpy_mass
        for element in "HONC":
            result[phase + "_" + element] = gas.elemental_mass_fraction(element)
    return dict(result, equilibrium_k=gas.T)


def jacobian(d):
    from jacobian.math import matrices
    from scipy.linalg import svdvals
    from sympy import Matrix

    a = Matrix([[int(v) for v in row] for row in d["matrix"]])
    rank, _ = matrices.rank(a)
    gram = matrices.multiply(a.T, a)
    high, low = svdvals(d["matrix"])
    return dict(rank=int(rank), gram_trace=int(gram.trace()), high=float(high), low=float(low))


def main():
    root = Path(sys.executable).parent.parent
    site = root / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages"
    sys.path.append(str(site))
    request = json.load(sys.stdin)
    engine = request["engine"]
    challenge = [request["nonce"], engine, sys.implementation.name, list(sys.version_info)]
    proof = hashlib.sha256(json.dumps(challenge, separators=(",", ":")).encode()).hexdigest()

    def reply(**fields):
        print(json.dumps(dict(proof=proof, python_version=".".join(map(str, sys.version_info[:3])),
                              **fields), allow_nan=False))

    functions = dict(deepinv=deepinv, mitsuba=mitsuba, coolprop=coolprop,
                     cantera=cantera, jacobian=jacobian)
    try:
        engine_version = version(engine)
        if engine == "jacobian":
            if version("mcp") != "2.2.0":
                reply(status="incompatible")
                return
            from jacobian.math import matrices
            from scipy.linalg import svdvals
        elif engine == "mitsuba":
            import mitsuba as mi
            mi.set_variant("scalar_rgb")
        elif engine == "deepinv":
            from deepinv.physics import LinearPhysics
        elif engine == "coolprop":
            from CoolProp.CoolProp import PropsSI
        elif engine == "cantera":
            from cantera import Solution
    except ImportError:
        reply(status="missing")
        return
    results = [functions[engine](case) for case in request["cases"]]
    reply(engine_version=engine_version, measurements=results)


if __name__ == "__main__":
    main()
