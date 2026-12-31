---
name: ignition-mechanism-check
description: "Use for temperature traces, ignition delay or mechanism rankings. Check the claim against measured or synthetic inputs and report counterexamples."
license: Apache-2.0
compatibility: Python 3.10+ standard library. Optional MycEvo service and isolated external profiles.
metadata:
  version: "0.2.0-rc.1"
  skill-author: MycEvo
  domain: combustion
  tool_id: combustion.ignition_check
  contract: "1"
---

# Ignition delay check

Is the maximum heating rate isolated and interior? Multiple peaks, censored peaks and unresolved step drift prevent unique ranking.

## Inputs and offline controls

Use increasing time_ms, temperature_k and one constraint (pressure or volume). Supply optional half_step and alternate traces with the same keys. See the [method and assumptions](references/method.md) before using field data.

Run [the checker](scripts/check.py) from this directory. To keep the check standalone, use Python's `-IS` flags. With MycEvo available, the default command also records a receipt in the current workspace.

```sh
python scripts/check.py --demo good --json
python scripts/check.py --demo bad --json
python scripts/check.py --input assets/good.json --json
```

- [Control](assets/good.json) exits 0 with `consistent_on_tests`. At 0, 1, 2, 3 ms the series 300, 301, 311, 312 K peaks at 10 K/ms, giving 1.5 ms.
- [Counterexample](assets/bad.json) exits 3 with `contradicted` and `peak_censored`. Deleting the last point censors the maximum.

## Service workflow

With the Arsenal CLI available, check the plan for `combustion.ignition_check`. Proceed only for an executable builtin. Set `RUN_ID` from the run response's `data.run_id` before verification.

```sh
inputs="$(cat assets/good.json)"
mycevo arsenal doctor --json
mycevo arsenal plan combustion.ignition_check --inputs "$inputs" --json
mycevo arsenal run combustion.ignition_check --inputs "$inputs" --json
mycevo arsenal verify "$RUN_ID" --json
mycevo arsenal replay "$RUN_ID" --json
```

## Stop conditions

BYO-Env profiles are `cantera`. Export Cantera ReactorNet traces at matched initial state and reactor constraint. Record mechanism digest and repeat at half the time step. Flame speed requires a separate comparison.

Stop on invalid input or an inconclusive result (2), a requested external engine (4) or execution failure (5). Never substitute a local run for an external request. Report Evidence, Unknowns and Falsification together. A counterexample blocks the scoped claim. Every completed run stays `executed_unverified` pending review.
