---
name: thermal-cycle-audit
description: "Use for heat-engine efficiency, refrigeration COP or entropy production. Check the claim against measured or synthetic inputs and report counterexamples."
license: Apache-2.0
compatibility: Python 3.10+ standard library. Optional MycEvo service and isolated external profiles.
metadata:
  version: "0.2.0-rc.1"
  skill-author: MycEvo
  domain: thermodynamics
  tool_id: thermo.cycle_audit
  contract: "1"
---

# Cycle audit

Do heat and work close with nonnegative entropy production? Effective reservoir temperatures and omitted flows limit the balance.

## Inputs and offline controls

Use signed heats into the cycle and work out in kJ/kg, reservoir K and separate energy and entropy tolerances. Select engine or refrigerator. See the [method and assumptions](references/method.md) before using field data.

Run [the checker](scripts/check.py) from this directory. To keep the check standalone, use Python's `-IS` flags. With MycEvo available, the default command also records a receipt in the current workspace.

```sh
python scripts/check.py --demo good --json
python scripts/check.py --demo bad --json
python scripts/check.py --input assets/good.json --json
```

- [Control](assets/good.json) exits 0 with `consistent_on_tests`. Taking 100 kJ/kg at 600 K and rejecting 50 at 300 K with work 50 gives η = 0.5 and zero entropy generation.
- [Counterexample](assets/bad.json) exits 3 with `contradicted` and `negative_entropy_generation`. Rejecting 40 and delivering 60 closes energy but produces −0.03333 kJ/(kg K).

## Service workflow

With the Arsenal CLI available, check the plan for `thermo.cycle_audit`. Proceed only for an executable builtin. Set `RUN_ID` from the run response's `data.run_id` before verification.

```sh
inputs="$(cat assets/good.json)"
mycevo arsenal doctor --json
mycevo arsenal plan thermo.cycle_audit --inputs "$inputs" --json
mycevo arsenal run thermo.cycle_audit --inputs "$inputs" --json
mycevo arsenal verify "$RUN_ID" --json
mycevo arsenal replay "$RUN_ID" --json
```

## Stop conditions

BYO-Env profiles are `coolprop`. Use one CoolProp reference and phase convention across states. Convert PropsSI enthalpy and entropy from J to kJ per kg before comparing.

Stop on invalid input or an inconclusive result (2), a requested external engine (4) or execution failure (5). Never substitute a local run for an external request. Report Evidence, Unknowns and Falsification together. A counterexample blocks the scoped claim. Every completed run stays `executed_unverified` pending review.
