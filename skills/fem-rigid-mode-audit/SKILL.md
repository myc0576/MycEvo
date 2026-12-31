---
name: fem-rigid-mode-audit
description: "Use for constrained bar stiffness, free rigid modes or static uniqueness. Check the claim against measured or synthetic inputs and report counterexamples."
license: Apache-2.0
compatibility: Python 3.10+ standard library. Optional MycEvo service and isolated external profiles.
metadata:
  version: "0.2.0-rc.1"
  skill-author: MycEvo
  domain: mechanical-cae
  tool_id: mechanics.fem_rigid_mode
  contract: "1"
---

# FEM rigid mode audit

Does the constrained static system have a unique stable solution? A free rigid mode may be physical. Contact and nonlinear constraints require separate study.

## Inputs and offline controls

Use symmetric k (N/m), positive definite m (kg), load_n, zero-based fixed indices and numerical atol in scaled SI coordinates. Optional rigid_basis rows describe candidate modes. See the [method and assumptions](references/method.md) before using field data.

Run [the checker](scripts/check.py) from this directory. To keep the check standalone, use Python's `-IS` flags. With MycEvo available, the default command also records a receipt in the current workspace.

```sh
python scripts/check.py --demo good --json
python scripts/check.py --demo bad --json
python scripts/check.py --input assets/good.json --json
```

- [Control](assets/good.json) exits 0 with `consistent_on_tests`. The two-node unit bar has eigenvalues 0 and 2 s⁻². Fixing the left end gives right displacement 1 m and left reaction −1 N.
- [Counterexample](assets/bad.json) exits 3 with `contradicted` and `unconstrained_mode`. Removing the support leaves a zero eigenvalue when uniqueness is required.

## Service workflow

With the Arsenal CLI available, check the plan for `mechanics.fem_rigid_mode`. Proceed only for an executable builtin. Set `RUN_ID` from the run response's `data.run_id` before verification.

```sh
inputs="$(cat assets/good.json)"
mycevo arsenal doctor --json
mycevo arsenal plan mechanics.fem_rigid_mode --inputs "$inputs" --json
mycevo arsenal run mechanics.fem_rigid_mode --inputs "$inputs" --json
mycevo arsenal verify "$RUN_ID" --json
mycevo arsenal replay "$RUN_ID" --json
```

## Stop conditions

BYO-Env profiles are `openpaso`, `dolfinx`. Use openPASO or DOLFINx to export matrices before constraint elimination. Preserve degree-of-freedom numbering. Do not prescribe a universal rigid-mode count.

Stop on invalid input or an inconclusive result (2), a requested external engine (4) or execution failure (5). Never substitute a local run for an external request. Report Evidence, Unknowns and Falsification together. A counterexample blocks the scoped claim. Every completed run stays `executed_unverified` pending review.
