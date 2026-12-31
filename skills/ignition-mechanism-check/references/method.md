# Ignition delay check

## Scope and units

Use increasing time_ms, temperature_k and one constraint (pressure or volume). Supply optional half_step and alternate traces with the same keys.

Interval midpoint in ms under matched constraints. Optional half-step and alternative mechanism curves from BYO Cantera. Multiple peaks, censored peaks and unresolved step drift prevent unique ranking.

## Calculation

Compute sᵢ = (Tᵢ₊₁ − Tᵢ)/(tᵢ₊₁ − tᵢ). For a unique positive interior maximum report (tᵢ₊₁ + tᵢ)/2. Ties or multiple peaks are inconclusive. Reject constraint_mismatch. If step drift exceeds the mechanism gap, leave the ranking open.

## Reproduce the check

From the skill directory run `python -IS scripts/check.py --input assets/good.json --json`. At 0, 1, 2, 3 ms the series 300, 301, 311, 312 K peaks at 10 K/ms, giving 1.5 ms. Repeat with [the altered input](../assets/bad.json). Deleting the last point censors the maximum. Expect `peak_censored`.

For rounded analytical comparisons allow an absolute difference of 10⁻¹⁰ plus 10⁻⁸ times the reference magnitude. Integer counts are exact. Input tolerances control the actual decision. Set them from the experiment and discretization before interpreting real observations.

## Independent comparison

Export Cantera ReactorNet traces at matched initial state and reactor constraint. Record mechanism digest and repeat at half the time step. Flame speed requires a separate comparison. Keep `cantera` in separate environments and record versions, source units and input digests. External profiles are for planning only. No provider is installed, launched or verified by these examples.
