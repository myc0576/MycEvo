# Battery electrothermal audit

## Scope and units

Use Ah, discharge-positive A, actual segment durations s, Ω, J/K, outward cooling W, signed fractional delta_soc and delta_k. Supply independent tolerances in C and J.

Discharge positive. Piecewise constant current and cooling. Optional total heat replaces ohmic heat for BYO PyBaMM. Entropic and reaction heating, ageing and local temperature gradients can affect real cells.

## Calculation

Check rQ = 3600 C_Ah ΔSOC + ΣIΔt and rT = Cth ΔT − Σ(P − Qout)Δt. Use P = I²R unless total_heat_w replaces it. A heat discrepancy triggers thermal_nonclosure. Keep charge and energy tolerances separate.

## Reproduce the check

From the skill directory run `python -IS scripts/check.py --input assets/good.json --json`. 2 Ah, 2 A, 360 s, 0.05 Ω and 100 J/K without cooling imply ΔSOC = −0.1 and ΔT = 0.72 K from 72 J. Repeat with [the altered input](../assets/bad.json). Reversing the SOC change creates a 1440 C residual. Expect `charge_nonclosure`.

For rounded analytical comparisons allow an absolute difference of 10⁻¹⁰ plus 10⁻⁸ times the reference magnitude. Integer counts are exact. Input tolerances control the actual decision. Set them from the experiment and discretization before interpreting real observations.

## Independent comparison

Use the PyBaMM thermal solution, actual cutoff time, parameter set and total heat. Avoid adding ohmic heat twice. Do not infer cell safety from this lumped balance. Keep `pybamm` in separate environments and record versions, source units and input digests. External profiles are for planning only. No provider is installed, launched or verified by these examples.
