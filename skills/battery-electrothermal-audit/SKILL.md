---
name: battery-electrothermal-audit
description: "Use for battery discharge traces, state-of-charge drift or a lumped heat budget. Check the claim against measured or synthetic inputs and report counterexamples."
license: Apache-2.0
compatibility: Python 3.10+ standard library. Optional MycEvo service and isolated external profiles.
metadata:
  version: "0.2.0-rc.1"
  skill-author: MycEvo
  domain: mechanical-cae
  tool_id: energy.battery_electrothermal
  contract: "1"
---

# Battery electrothermal audit

Do state of charge and temperature close over the actual segment durations? Entropic and reaction heating, ageing and local temperature gradients can affect real cells.

## Inputs and offline controls

Use Ah, discharge-positive A, actual segment durations s, Ω, J/K, outward cooling W, signed fractional delta_soc and delta_k. Supply independent tolerances in C and J. See the [method and assumptions](references/method.md) before using field data.

Run [the checker](scripts/check.py) from this directory. To keep the check standalone, use Python's `-IS` flags. With MycEvo available, the default command also records a receipt in the current workspace.

```sh
python scripts/check.py --demo good --json
python scripts/check.py --demo bad --json
python scripts/check.py --input assets/good.json --json
```

- [Control](assets/good.json) exits 0 with `consistent_on_tests`. 2 Ah, 2 A, 360 s, 0.05 Ω and 100 J/K without cooling imply ΔSOC = −0.1 and ΔT = 0.72 K from 72 J.
- [Counterexample](assets/bad.json) exits 3 with `contradicted` and `charge_nonclosure`. Reversing the SOC change creates a 1440 C residual.

## Service workflow

With the Arsenal CLI available, check the plan for `energy.battery_electrothermal`. Proceed only for an executable builtin. Set `RUN_ID` from the run response's `data.run_id` before verification.

```sh
inputs="$(cat assets/good.json)"
mycevo arsenal doctor --json
mycevo arsenal plan energy.battery_electrothermal --inputs "$inputs" --json
mycevo arsenal run energy.battery_electrothermal --inputs "$inputs" --json
mycevo arsenal verify "$RUN_ID" --json
mycevo arsenal replay "$RUN_ID" --json
```

## Stop conditions

BYO-Env profiles are `pybamm`. Use the PyBaMM thermal solution, actual cutoff time, parameter set and total heat. Avoid adding ohmic heat twice. Do not infer cell safety from this lumped balance.

Stop on invalid input or an inconclusive result (2), a requested external engine (4) or execution failure (5). Never substitute a local run for an external request. Report Evidence, Unknowns and Falsification together. A counterexample blocks the scoped claim. Every completed run stays `executed_unverified` pending review.
