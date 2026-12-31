---
name: cfd-grid-convergence
description: "Use for three-grid CFD refinement, mass closure or Courant diagnostics. Check the claim against measured or synthetic inputs and report counterexamples."
license: Apache-2.0
compatibility: Python 3.10+ standard library. Optional MycEvo service and isolated external profiles.
metadata:
  version: "0.2.0-rc.1"
  skill-author: MycEvo
  domain: fluids
  tool_id: fluids.grid_convergence
  contract: "1"
---

# Three-grid convergence and GCI

Is equal-ratio refinement monotone with positive observed order? Near-zero reference values and iterative error can invalidate GCI. No universal Courant limit.

## Inputs and offline controls

Supply r > 1 and three f values in one common unit from fine to coarse. Optional mass uses inward kg/s, source, storage and tolerance. Courant data use seconds, m³ and m³/s. See the [method and assumptions](references/method.md) before using field data.

Run [the checker](scripts/check.py) from this directory. To keep the check standalone, use Python's `-IS` flags. With MycEvo available, the default command also records a receipt in the current workspace.

```sh
python scripts/check.py --demo good --json
python scripts/check.py --demo bad --json
python scripts/check.py --input assets/good.json --json
```

- [Control](assets/good.json) exits 0 with `consistent_on_tests`. r = 2 and [101,104,116] give p = 2, extrapolation 100 and GCI ≈ 1.2376%.
- [Counterexample](assets/bad.json) exits 3 with `contradicted` and `oscillatory_sequence`. Changing the coarse value to 100 reverses the difference sign.

## Service workflow

With the Arsenal CLI available, check the plan for `fluids.grid_convergence`. Proceed only for an executable builtin. Set `RUN_ID` from the run response's `data.run_id` before verification.

```sh
inputs="$(cat assets/good.json)"
mycevo arsenal doctor --json
mycevo arsenal plan fluids.grid_convergence --inputs "$inputs" --json
mycevo arsenal run fluids.grid_convergence --inputs "$inputs" --json
mycevo arsenal verify "$RUN_ID" --json
mycevo arsenal replay "$RUN_ID" --json
```

## Stop conditions

BYO-Env profiles are `openfoam`, `openpaso`. Export OpenFOAM face fluxes and cell volumes with solver and time scheme. Read compatible openPASO reports separately. An omitted outlet may trigger mass_nonclosure.

Stop on invalid input or an inconclusive result (2), a requested external engine (4) or execution failure (5). Never substitute a local run for an external request. Report Evidence, Unknowns and Falsification together. A counterexample blocks the scoped claim. Every completed run stays `executed_unverified` pending review.
