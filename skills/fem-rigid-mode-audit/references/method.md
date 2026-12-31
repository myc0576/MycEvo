# FEM rigid mode audit

## Scope and units

Use symmetric k (N/m), positive definite m (kg), load_n, zero-based fixed indices and numerical atol in scaled SI coordinates. Optional rigid_basis rows describe candidate modes.

Real symmetric stiffness in N/m, SPD mass in kg, fixed zero-based DOFs. Optional rigid basis rows and BYO DOLFINx or openPASO. A free rigid mode may be physical. Contact and nonlinear constraints require separate study.

## Calculation

With M = LLᵀ diagonalize L⁻¹KL⁻ᵀ and recover M-normalized modes. Check eigen residuals and optional ‖Kv‖/‖v‖. Require a positive constrained spectrum above atol. Solve Kff uf = ff by modal expansion and evaluate Ku − f, separating fixed reactions from free residuals.

## Reproduce the check

From the skill directory run `python -IS scripts/check.py --input assets/good.json --json`. The two-node unit bar has eigenvalues 0 and 2 s⁻². Fixing the left end gives right displacement 1 m and left reaction −1 N. Repeat with [the altered input](../assets/bad.json). Removing the support leaves a zero eigenvalue when uniqueness is required. Expect `unconstrained_mode`.

For rounded analytical comparisons allow an absolute difference of 10⁻¹⁰ plus 10⁻⁸ times the reference magnitude. Integer counts are exact. Input tolerances control the actual decision. Set them from the experiment and discretization before interpreting real observations.

## Independent comparison

Use openPASO or DOLFINx to export matrices before constraint elimination. Preserve degree-of-freedom numbering. Do not prescribe a universal rigid-mode count. Keep `openpaso`, `dolfinx` in separate environments and record versions, source units and input digests. External profiles are for planning only. No provider is installed, launched or verified by these examples.
