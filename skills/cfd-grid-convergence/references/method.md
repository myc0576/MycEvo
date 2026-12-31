# Three-grid convergence and GCI

## Scope and units

Supply r > 1 and three f values in one common unit from fine to coarse. Optional mass uses inward kg/s, source, storage and tolerance. Courant data use seconds, m³ and m³/s.

Fine to coarse. Optional volumetric face fluxes for Courant numbers and signed inlet mass flows from BYO OpenFOAM or openPASO. Near-zero reference values and iterative error can invalidate GCI. No universal Courant limit.

## Calculation

Δ₂₁ = f₂ − f₁, Δ₃₂ = f₃ − f₂. Require equal refinement, matching difference signs and p = ln(Δ₃₂/Δ₂₁)/ln r > 0. GCI₁₂ = 1.25 |Δ₂₁/f₁|/(rᵖ − 1). Extrapolate f₁ − Δ₂₁/(rᵖ − 1). Compare GCI₂₃/(rᵖ GCI₁₂) to unity. Co = Δt Σ|φ|/(2V). Check Σin + source − storage within the declared tolerance.

## Reproduce the check

From the skill directory run `python -IS scripts/check.py --input assets/good.json --json`. r = 2 and [101,104,116] give p = 2, extrapolation 100 and GCI ≈ 1.2376%. Repeat with [the altered input](../assets/bad.json). Changing the coarse value to 100 reverses the difference sign. Expect `oscillatory_sequence`.

For rounded analytical comparisons allow an absolute difference of 10⁻¹⁰ plus 10⁻⁸ times the reference magnitude. Integer counts are exact. Input tolerances control the actual decision. Set them from the experiment and discretization before interpreting real observations.

## Independent comparison

Export OpenFOAM face fluxes and cell volumes with solver and time scheme. Read compatible openPASO reports separately. An omitted outlet may trigger mass_nonclosure. Keep `openfoam`, `openpaso` in separate environments and record versions, source units and input digests. External profiles are for planning only. No provider is installed, launched or verified by these examples.
