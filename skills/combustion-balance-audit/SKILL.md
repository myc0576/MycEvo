---
name: combustion-balance-audit
description: "Use for reaction stoichiometry or a constant-cp outlet estimate. Check the claim against measured or synthetic inputs and report counterexamples."
license: Apache-2.0
compatibility: Python 3.10+ standard library. Optional MycEvo service and isolated external profiles.
metadata:
  version: "0.2.0-rc.1"
  skill-author: MycEvo
  domain: combustion
  tool_id: combustion.balance_audit
  contract: "1"
---

# Element and enthalpy balance

Is the reaction balanced and what is its constant-cp outlet temperature? Constant heat capacities and fixed products exclude dissociation and equilibrium changes.

## Inputs and offline controls

Supply element counts by species, atomic masses (g/mol), signed amounts ν (mol), formation enthalpies (J/mol), cp (J/mol/K), initial K and molar tolerance. Products are positive. See the [method and assumptions](references/method.md) before using field data.

Run [the checker](scripts/check.py) from this directory. To keep the check standalone, use Python's `-IS` flags. With MycEvo available, the default command also records a receipt in the current workspace.

```sh
python scripts/check.py --demo good --json
python scripts/check.py --demo bad --json
python scripts/check.py --input assets/good.json --json
```

- [Control](assets/good.json) exits 0 with `consistent_on_tests`. CH₄ + 2 O₂ → CO₂ + 2 H₂O gives zero residual, −100 kJ, 100 J/K and 1300 K from 300 K.
- [Counterexample](assets/bad.json) exits 3 with `contradicted` and `element_imbalance`. Lowering water to 1 mol leaves H and O deficits of 2 and 1 mol.

## Service workflow

With the Arsenal CLI available, check the plan for `combustion.balance_audit`. Proceed only for an executable builtin. Set `RUN_ID` from the run response's `data.run_id` before verification.

```sh
inputs="$(cat assets/good.json)"
mycevo arsenal doctor --json
mycevo arsenal plan combustion.balance_audit --inputs "$inputs" --json
mycevo arsenal run combustion.balance_audit --inputs "$inputs" --json
mycevo arsenal verify "$RUN_ID" --json
mycevo arsenal replay "$RUN_ID" --json
```

## Stop conditions

BYO-Env profiles are `cantera`. Hash the local mechanism and record the phase. Compare Cantera HP equilibrium at matched pressure, feed and enthalpy. Keep this synthetic heat table separate from equilibrium predictions.

Stop on invalid input or an inconclusive result (2), a requested external engine (4) or execution failure (5). Never substitute a local run for an external request. Report Evidence, Unknowns and Falsification together. A counterexample blocks the scoped claim. Every completed run stays `executed_unverified` pending review.
