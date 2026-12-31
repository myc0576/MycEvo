---
name: uq-sensitivity-audit
description: "Use for Sobol index order, binary factorial effects or SI addition. Check the claim against measured or synthetic inputs and report counterexamples."
license: Apache-2.0
compatibility: Python 3.10+ standard library. Optional MycEvo service and isolated external profiles.
metadata:
  version: "0.2.0-rc.1"
  skill-author: MycEvo
  domain: uq-verification
  tool_id: uq.sensitivity_audit
  contract: "1"
---

# Exact discrete sensitivity

Do labelled Sobol and Morris effects agree with the declared first-order indices? Correlated inputs, extrapolation and sample confidence intervals require other models.

## Inputs and offline controls

Supply labels, lexicographic full-factorial outputs for independent equiprobable 0/1 inputs, a reported first-order vector expected_first and atol. Optional terms carry seven SI exponents, positive scale and values. See the [method and assumptions](references/method.md) before using field data.

Run [the checker](scripts/check.py) from this directory. To keep the check standalone, use Python's `-IS` flags. With MycEvo available, the default command also records a receipt in the current workspace.

```sh
python scripts/check.py --demo good --json
python scripts/check.py --demo bad --json
python scripts/check.py --input assets/good.json --json
```

- [Control](assets/good.json) exits 0 with `consistent_on_tests`. For y = x + 2z, [0,2,1,3] yields S = ST = (0.2,0.8), μ* = (1,2) and σ = 0.
- [Counterexample](assets/bad.json) exits 3 with `contradicted` and `dimension_mismatch`. Adding seconds to metres invalidates the sum. Swapping factor columns while keeping labels gives sensitivity_order_mismatch.

## Service workflow

With the Arsenal CLI available, check the plan for `uq.sensitivity_audit`. Proceed only for an executable builtin. Set `RUN_ID` from the run response's `data.run_id` before verification.

```sh
inputs="$(cat assets/good.json)"
mycevo arsenal doctor --json
mycevo arsenal plan uq.sensitivity_audit --inputs "$inputs" --json
mycevo arsenal run uq.sensitivity_audit --inputs "$inputs" --json
mycevo arsenal verify "$RUN_ID" --json
mycevo arsenal replay "$RUN_ID" --json
```

## Stop conditions

BYO-Env profiles are `salib`, `jacobian`. Record SALib design, seed, parameter order, second-order switch and intervals. Use Jacobian for a separate variance check only. Sampling error requires its own interval.

Stop on invalid input or an inconclusive result (2), a requested external engine (4) or execution failure (5). Never substitute a local run for an external request. Report Evidence, Unknowns and Falsification together. A counterexample blocks the scoped claim. Every completed run stays `executed_unverified` pending review.
