# Weighted POD and DMD

## Scope and units

Use uniformly spaced time_s, two-component snapshots and targets in a common normalized velocity scale, positive relative area weights, 0/1 validity mask and normalized atol.

Equal time steps. Rows are snapshots, area weights act on columns. Fit centered valid training pairs and reserve the last valid pair. Optional BYO OpenPIV. Sampling aliasing and unobserved spatial dynamics remain unresolved.

## Calculation

Center on the valid source mean and apply √W to both arrays. Factor weighted sources by SVD, report σᵢ²/Σσ² and check W-orthogonality after undoing the weights. Fit DMD on all but the final valid pair with cutoff 10⁻¹²σmax. Test training and held-out Euclidean errors.

## Reproduce the check

From the skill directory run `python -IS scripts/check.py --input assets/good.json --json`. Four quarter-turn states (1,0), (0,1), (−1,0), (0,−1) split energy equally and give eigenvalues ±i. Repeat with [the altered input](../assets/bad.json). Swapping only the first two targets breaks the evolution while preserving source POD energy. Expect `snapshot_mismatch`.

For rounded analytical comparisons allow an absolute difference of 10⁻¹⁰ plus 10⁻⁸ times the reference magnitude. Integer counts are exact. Input tolerances control the actual decision. Set them from the experiment and discretization before interpreting real observations.

## Independent comparison

Export OpenPIV velocities, time step and masks. Verify axis orientation on a uniform translation. Equal singular values identify a subspace, so avoid comparing individual mode signs. Keep `openpiv` in separate environments and record versions, source units and input digests. External profiles are for planning only. No provider is installed, launched or verified by these examples.
