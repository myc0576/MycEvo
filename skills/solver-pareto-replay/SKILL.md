---
name: solver-pareto-replay
description: "Use for a frozen solver leaderboard, Pareto front or universal dominance claim. Check the claim against measured or synthetic inputs and report counterexamples."
license: Apache-2.0
compatibility: Python 3.10+ standard library. Optional MycEvo service and isolated external profiles.
metadata:
  version: "0.2.0-rc.1"
  skill-author: MycEvo
  domain: uq-verification
  tool_id: verification.solver_pareto
  contract: "1"
---

# Solver Pareto replay

Does the frozen evidence support the reported front and any universal winner? Timing noise, memory coverage and independent reference quality remain open.

## Inputs and offline controls

Provide labelled runs with problem, reference, hardware, budget, tolerance, status, error/s/bytes objectives, digest and claimed_front. A winner is optional. See the [method and assumptions](references/method.md) before using field data.

Run [the checker](scripts/check.py) from this directory. To keep the check standalone, use Python's `-IS` flags. With MycEvo available, the default command also records a receipt in the current workspace.

```sh
python scripts/check.py --demo good --json
python scripts/check.py --demo bad --json
python scripts/check.py --input assets/good.json --json
```

- [Control](assets/good.json) exits 0 with `consistent_on_tests`. A = (1,5,2), B = (2,3,2), C = (3,6,4) yield A and B on the front. B's 3 s refutes A as universal winner.
- [Counterexample](assets/bad.json) exits 3 with `contradicted` and `evidence_digest_mismatch`. Changing C to (0,1,1) without a new digest breaks evidence integrity. This invalidates the report and leaves physical performance unresolved.

## Service workflow

With the Arsenal CLI available, check the plan for `verification.solver_pareto`. Proceed only for an executable builtin. Set `RUN_ID` from the run response's `data.run_id` before verification.

```sh
inputs="$(cat assets/good.json)"
mycevo arsenal doctor --json
mycevo arsenal plan verification.solver_pareto --inputs "$inputs" --json
mycevo arsenal run verification.solver_pareto --inputs "$inputs" --json
mycevo arsenal verify "$RUN_ID" --json
mycevo arsenal replay "$RUN_ID" --json
```

## Stop conditions

BYO-Env profiles are `openpaso`, `tooluniverse`. Import openPASO reports with identical measurement definitions. ToolUniverse contributes catalog provenance only. For timing studies warm up once, interleave five or more runs and publish raw values, median, IQR and memory coverage.

Stop on invalid input or an inconclusive result (2), a requested external engine (4) or execution failure (5). Never substitute a local run for an external request. Report Evidence, Unknowns and Falsification together. A counterexample blocks the scoped claim. Every completed run stays `executed_unverified` pending review.
