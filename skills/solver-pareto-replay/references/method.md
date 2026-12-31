# Solver Pareto replay

## Scope and units

Provide labelled runs with problem, reference, hardware, budget, tolerance, status, error/s/bytes objectives, digest and claimed_front. A winner is optional.

Minimize error, wall seconds and peak RSS bytes. SHA-256 covers compact sorted label-to-objectives JSON. Optional BYO openPASO or ToolUniverse. Timing noise, memory coverage and independent reference quality remain open.

## Calculation

Hash the label-to-objectives map as compact sorted UTF-8 JSON with SHA-256. Require matching context, successful runs and exact units error,s,bytes. A dominates B when every objective is ≤ and at least one is smaller. Remove dominated labels, then compare the submitted front and optional winner.

## Reproduce the check

From the skill directory run `python -IS scripts/check.py --input assets/good.json --json`. A = (1,5,2), B = (2,3,2), C = (3,6,4) yield A and B on the front. B's 3 s refutes A as universal winner. Repeat with [the altered input](../assets/bad.json). Changing C to (0,1,1) without a new digest breaks evidence integrity. This invalidates the report and leaves physical performance unresolved. Expect `evidence_digest_mismatch`.

For rounded analytical comparisons allow an absolute difference of 10⁻¹⁰ plus 10⁻⁸ times the reference magnitude. Integer counts are exact. Input tolerances control the actual decision. Set them from the experiment and discretization before interpreting real observations.

## Independent comparison

Import openPASO reports with identical measurement definitions. ToolUniverse contributes catalog provenance only. For timing studies warm up once, interleave five or more runs and publish raw values, median, IQR and memory coverage. Keep `openpaso`, `tooluniverse` in separate environments and record versions, source units and input digests. External profiles are for planning only. No provider is installed, launched or verified by these examples.
