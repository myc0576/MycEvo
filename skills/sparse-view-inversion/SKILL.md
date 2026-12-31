---
name: sparse-view-inversion
description: "Use for sparse projection data and a proposed L2 noise budget. Check the claim against measured or synthetic inputs and report counterexamples."
license: Apache-2.0
compatibility: Python 3.10+ standard library. Optional MycEvo service and isolated external profiles.
metadata:
  version: "0.2.0-rc.1"
  skill-author: MycEvo
  domain: inverse-optics
  tool_id: inverse.sparse_inversion
  contract: "1"
---

# Sparse view inversion

Does even the least-squares residual exceed the stated noise bound? Calibration, noise correlation, scattering and identifiability remain open.

## Inputs and offline controls

Use a real normalized matrix a (up to 6 × 6), observations b and nonnegative delta in the same signal scale. Optionally supply holdout.row and holdout.observed. See the [method and assumptions](references/method.md) before using field data.

Run [the checker](scripts/check.py) from this directory. To keep the check standalone, use Python's `-IS` flags. With MycEvo available, the default command also records a receipt in the current workspace.

```sh
python scripts/check.py --demo good --json
python scripts/check.py --demo bad --json
python scripts/check.py --input assets/good.json --json
```

- [Control](assets/good.json) exits 0 with `consistent_on_tests`. b = [2,2,2,2] gives near-zero residual. The diagonal view [1,0,0,1] separates the null-space pair at 3 and 1.
- [Counterexample](assets/bad.json) exits 3 with `contradicted` and `model_incompatible`. Adding 1 to the first reading gives minimum residual 0.5 above δ = 0.1.

## Service workflow

With the Arsenal CLI available, check the plan for `inverse.sparse_inversion`. Proceed only for an executable builtin. Set `RUN_ID` from the run response's `data.run_id` before verification.

```sh
inputs="$(cat assets/good.json)"
mycevo arsenal doctor --json
mycevo arsenal plan inverse.sparse_inversion --inputs "$inputs" --json
mycevo arsenal run inverse.sparse_inversion --inputs "$inputs" --json
mycevo arsenal verify "$RUN_ID" --json
mycevo arsenal replay "$RUN_ID" --json
```

## Stop conditions

BYO-Env profiles are `deepinv`, `pylops`, `mitsuba`. Match geometry in PyLops or DeepInverse. Check only pure absorption with Mitsuba scalar_rgb and exp(−τ). A good fit leaves uniqueness open.

Stop on invalid input or an inconclusive result (2), a requested external engine (4) or execution failure (5). Never substitute a local run for an external request. Report Evidence, Unknowns and Falsification together. A counterexample blocks the scoped claim. Every completed run stays `executed_unverified` pending review.
