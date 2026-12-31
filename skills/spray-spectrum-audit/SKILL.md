---
name: spray-spectrum-audit
description: "Use for a reported Sauter mean or a conversion between count and volume spectra. Check the claim against measured or synthetic inputs and report counterexamples."
license: Apache-2.0
compatibility: Python 3.10+ standard library. Optional MycEvo service and isolated external profiles.
metadata:
  version: "0.2.0-rc.1"
  skill-author: MycEvo
  domain: fluids
  tool_id: fluids.spray_spectrum
  contract: "1"
---

# Spray spectrum audit

Does the reported Sauter mean match the binned spectrum? Truncation, depth of field and missing small droplets bias the moments.

## Inputs and offline controls

Use positive diameters, nonnegative weights, basis number or volume, and m, mm or um for both reported_d32 and atol. Optional phase quantities use SI. See the [method and assumptions](references/method.md) before using field data.

Run [the checker](scripts/check.py) from this directory. To keep the check standalone, use Python's `-IS` flags. With MycEvo available, the default command also records a receipt in the current workspace.

```sh
python scripts/check.py --demo good --json
python scripts/check.py --demo bad --json
python scripts/check.py --input assets/good.json --json
```

- [Control](assets/good.json) exits 0 with `consistent_on_tests`. Equal counts at 10 and 20 μm give D₃₂ = 18 μm. Volume weights 1 and 8 give the same result.
- [Counterexample](assets/bad.json) exits 3 with `contradicted` and `moment_mismatch`. Reporting the arithmetic mean 15 μm breaks the moment comparison.

## Service workflow

With the Arsenal CLI available, check the plan for `fluids.spray_spectrum`. Proceed only for an executable builtin. Set `RUN_ID` from the run response's `data.run_id` before verification.

```sh
inputs="$(cat assets/good.json)"
mycevo arsenal doctor --json
mycevo arsenal plan fluids.spray_spectrum --inputs "$inputs" --json
mycevo arsenal run fluids.spray_spectrum --inputs "$inputs" --json
mycevo arsenal verify "$RUN_ID" --json
mycevo arsenal replay "$RUN_ID" --json
```

## Stop conditions

BYO-Env profiles are `pot`. Use POT on normalized spectra in a common basis. Identical distributions have W₁ = 0 and a 2 μm translation gives W₁ = 2 μm.

Stop on invalid input or an inconclusive result (2), a requested external engine (4) or execution failure (5). Never substitute a local run for an external request. Report Evidence, Unknowns and Falsification together. A counterexample blocks the scoped claim. Every completed run stays `executed_unverified` pending review.
