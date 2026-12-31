---
name: flow-modal-audit
description: "Use for paired flow snapshots, POD energy or DMD prediction. Check the claim against measured or synthetic inputs and report counterexamples."
license: Apache-2.0
compatibility: Python 3.10+ standard library. Optional MycEvo service and isolated external profiles.
metadata:
  version: "0.2.0-rc.1"
  skill-author: MycEvo
  domain: fluids
  tool_id: fluids.modal_audit
  contract: "1"
---

# Weighted POD and DMD

Are paired two-component snapshots compatible with one linear evolution? Sampling aliasing and unobserved spatial dynamics remain unresolved.

## Inputs and offline controls

Use uniformly spaced time_s, two-component snapshots and targets in a common normalized velocity scale, positive relative area weights, 0/1 validity mask and normalized atol. See the [method and assumptions](references/method.md) before using field data.

Run [the checker](scripts/check.py) from this directory. To keep the check standalone, use Python's `-IS` flags. With MycEvo available, the default command also records a receipt in the current workspace.

```sh
python scripts/check.py --demo good --json
python scripts/check.py --demo bad --json
python scripts/check.py --input assets/good.json --json
```

- [Control](assets/good.json) exits 0 with `consistent_on_tests`. Four quarter-turn states (1,0), (0,1), (−1,0), (0,−1) split energy equally and give eigenvalues ±i.
- [Counterexample](assets/bad.json) exits 3 with `contradicted` and `snapshot_mismatch`. Swapping only the first two targets breaks the evolution while preserving source POD energy.

## Service workflow

With the Arsenal CLI available, check the plan for `fluids.modal_audit`. Proceed only for an executable builtin. Set `RUN_ID` from the run response's `data.run_id` before verification.

```sh
inputs="$(cat assets/good.json)"
mycevo arsenal doctor --json
mycevo arsenal plan fluids.modal_audit --inputs "$inputs" --json
mycevo arsenal run fluids.modal_audit --inputs "$inputs" --json
mycevo arsenal verify "$RUN_ID" --json
mycevo arsenal replay "$RUN_ID" --json
```

## Stop conditions

BYO-Env profiles are `openpiv`. Export OpenPIV velocities, time step and masks. Verify axis orientation on a uniform translation. Equal singular values identify a subspace, so avoid comparing individual mode signs.

Stop on invalid input or an inconclusive result (2), a requested external engine (4) or execution failure (5). Never substitute a local run for an external request. Report Evidence, Unknowns and Falsification together. A counterexample blocks the scoped claim. Every completed run stays `executed_unverified` pending review.
