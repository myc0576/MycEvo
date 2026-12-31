---
name: tomography-adjoint-audit
description: "Use for a real tomography adjoint or a claim of unique nonnegative recovery. Check the claim against measured or synthetic inputs and report counterexamples."
license: Apache-2.0
compatibility: Python 3.10+ standard library. Optional MycEvo service and isolated external profiles.
metadata:
  version: "0.2.0-rc.1"
  skill-author: MycEvo
  domain: inverse-optics
  tool_id: inverse.tomography_adjoint
  contract: "1"
---

# Tomography adjoint and null space

Are weighted adjoints consistent and is a uniqueness claim contradicted? Finite probes and a numerical rank threshold cannot establish uniqueness under other priors.

## Inputs and offline controls

Supply normalized A and independent adjoint B (at most 6 × 6), positive diagonal domain and range weights, claim adjoint or unique, and absolute tolerance. See the [method and assumptions](references/method.md) before using field data.

Run [the checker](scripts/check.py) from this directory. To keep the check standalone, use Python's `-IS` flags. With MycEvo available, the default command also records a receipt in the current workspace.

```sh
python scripts/check.py --demo good --json
python scripts/check.py --demo bad --json
python scripts/check.py --input assets/good.json --json
```

- [Control](assets/good.json) exits 0 with `consistent_on_tests`. Row and column sums of a 2 × 2 field with B = Aᵀ give rank 3. The two fields differ by distance 2 with equal projections.
- [Counterexample](assets/bad.json) exits 3 with `contradicted` and `adjoint_mismatch`. Adding the identity to B breaks the weighted dot test.

## Service workflow

With the Arsenal CLI available, check the plan for `inverse.tomography_adjoint`. Proceed only for an executable builtin. Set `RUN_ID` from the run response's `data.run_id` before verification.

```sh
inputs="$(cat assets/good.json)"
mycevo arsenal doctor --json
mycevo arsenal plan inverse.tomography_adjoint --inputs "$inputs" --json
mycevo arsenal run inverse.tomography_adjoint --inputs "$inputs" --json
mycevo arsenal verify "$RUN_ID" --json
mycevo arsenal replay "$RUN_ID" --json
```

## Stop conditions

BYO-Env profiles are `pylops`, `deepinv`. Compare PyLops dottest and DeepInverse LinearPhysics on the same geometry and inner products. Complex operators need a conjugate-transpose test outside this real kernel.

Stop on invalid input or an inconclusive result (2), a requested external engine (4) or execution failure (5). Never substitute a local run for an external request. Report Evidence, Unknowns and Falsification together. A counterexample blocks the scoped claim. Every completed run stays `executed_unverified` pending review.
