# Spray spectrum audit

## Scope and units

Use positive diameters, nonnegative weights, basis number or volume, and m, mm or um for both reported_d32 and atol. Optional phase quantities use SI.

Reported D32 and tolerance use diameter_unit. Optional SI phase scales and BYO POT. Truncation, depth of field and missing small droplets bias the moments.

## Calculation

Recover n ∝ w/d³ for volume weights. Compute D₃₂ = Σnd³/Σnd² and compare to the submitted measurement. For a specified length D, We_g = ρgUrel²D/σ, Oh_l = μl/√(ρlσD) and Re_l = ρlUlD/μl. Keep phase velocities distinct.

## Reproduce the check

From the skill directory run `python -IS scripts/check.py --input assets/good.json --json`. Equal counts at 10 and 20 μm give D₃₂ = 18 μm. Volume weights 1 and 8 give the same result. Repeat with [the altered input](../assets/bad.json). Reporting the arithmetic mean 15 μm breaks the moment comparison. Expect `moment_mismatch`.

For rounded analytical comparisons allow an absolute difference of 10⁻¹⁰ plus 10⁻⁸ times the reference magnitude. Integer counts are exact. Input tolerances control the actual decision. Set them from the experiment and discretization before interpreting real observations.

## Independent comparison

Use POT on normalized spectra in a common basis. Identical distributions have W₁ = 0 and a 2 μm translation gives W₁ = 2 μm. Keep `pot` in separate environments and record versions, source units and input digests. External profiles are for planning only. No provider is installed, launched or verified by these examples.
