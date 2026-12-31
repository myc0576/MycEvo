# Sparse view inversion

## Scope and units

Use a real normalized matrix a (up to 6 × 6), observations b and nonnegative delta in the same signal scale. Optionally supply holdout.row and holdout.observed.

Real small matrices with an L2 noise radius. Optional held-out view and BYO DeepInverse, PyLops or Mitsuba. Calibration, noise correlation, scattering and identifiability remain open.

## Calculation

Solve min ‖Ax − b‖₂ with a 10⁻¹²σmax cutoff, then minimize ‖Ax − b‖² + λ‖x‖² for λ = 0, 10⁻⁴, 10⁻², 1 using SVD filters. Project the data onto the orthogonal complement of the column space with rational arithmetic to test equality at the noise boundary. If numerical truncation alone would exclude the model, mark the result inconclusive. Report solution norms, left residual and held-out errors. Reject the joint model and budget only when the unrestricted minimum exceeds δ.

## Reproduce the check

From the skill directory run `python -IS scripts/check.py --input assets/good.json --json`. b = [2,2,2,2] gives near-zero residual. The diagonal view [1,0,0,1] separates the null-space pair at 3 and 1. Repeat with [the altered input](../assets/bad.json). Adding 1 to the first reading gives minimum residual 0.5 above δ = 0.1. Expect `model_incompatible`.

For rounded analytical comparisons allow an absolute difference of 10⁻¹⁰ plus 10⁻⁸ times the reference magnitude. Integer counts are exact. Input tolerances control the actual decision. Set them from the experiment and discretization before interpreting real observations.

## Independent comparison

Match geometry in PyLops or DeepInverse. Check only pure absorption with Mitsuba scalar_rgb and exp(−τ). A good fit leaves uniqueness open. Keep `deepinv`, `pylops`, `mitsuba` in separate environments and record versions, source units and input digests. External profiles are for planning only. No provider is installed, launched or verified by these examples.
