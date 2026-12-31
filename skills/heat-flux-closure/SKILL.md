---
name: heat-flux-closure
description: "Use for finite-volume wall temperatures and independent face-flux closure. Check the claim against measured or synthetic inputs and report counterexamples."
license: Apache-2.0
compatibility: Python 3.10+ standard library. Optional MycEvo service and isolated external profiles.
metadata:
  version: "0.2.0-rc.1"
  skill-author: MycEvo
  domain: thermodynamics
  tool_id: thermo.heat_flux_closure
  contract: "1"
---

# Heat flux closure

Do cell-face flux differences match integrated sources? Contact resistance and multidimensional transport are excluded.

## Inputs and offline controls

Use k (W/m/K), length m, original boundary and cell-center K, volumetric source W/m³ and tolerance W/m². Order cells left to right. See the [method and assumptions](references/method.md) before using field data.

Run [the checker](scripts/check.py) from this directory. To keep the check standalone, use Python's `-IS` flags. With MycEvo available, the default command also records a receipt in the current workspace.

```sh
python scripts/check.py --demo good --json
python scripts/check.py --demo bad --json
python scripts/check.py --input assets/good.json --json
```

- [Control](assets/good.json) exits 0 with `consistent_on_tests`. 400/300 K boundaries give centers 375/325 K and three equal faces at 100 W/m².
- [Counterexample](assets/bad.json) exits 3 with `contradicted` and `flux_nonclosure`. Halving only the right RHS gives centers 337.5/212.5 K. Reusing the original 300 K boundary exposes a 600 W/m² discrepancy.

## Service workflow

With the Arsenal CLI available, check the plan for `thermo.heat_flux_closure`. Proceed only for an executable builtin. Set `RUN_ID` from the run response's `data.run_id` before verification.

```sh
inputs="$(cat assets/good.json)"
mycevo arsenal doctor --json
mycevo arsenal plan thermo.heat_flux_closure --inputs "$inputs" --json
mycevo arsenal run thermo.heat_flux_closure --inputs "$inputs" --json
mycevo arsenal verify "$RUN_ID" --json
mycevo arsenal replay "$RUN_ID" --json
```

## Stop conditions

BYO-Env profiles are `coolprop`. Use CoolProp to check k at a documented state. Stop if property variation invalidates a constant k. Never infer wall closure from a solver residual alone.

Stop on invalid input or an inconclusive result (2), a requested external engine (4) or execution failure (5). Never substitute a local run for an external request. Report Evidence, Unknowns and Falsification together. A counterexample blocks the scoped claim. Every completed run stays `executed_unverified` pending review.
