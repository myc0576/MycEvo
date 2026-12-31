# Tomography adjoint and null space

## Scope and units

Supply normalized A and independent adjoint B (at most 6 × 6), positive diagonal domain and range weights, claim adjoint or unique, and absolute tolerance.

Real matrices, positive diagonal weights, seeded probes and nonnegative fields. Optional BYO PyLops or DeepInverse. Finite probes and a numerical rank threshold cannot establish uniqueness under other priors.

## Calculation

With seed 653, compare (Ax)ᵀWᵧy and xᵀWₓBy on eight random pairs. Count singular values above 10⁻¹²σmax. Normalize a right null vector v by its largest absolute entry. Test separated nonnegative fields x± = 1 ± v/2 and their projection gap. Under claim unique, a gap within atol triggers nonunique_witness.

## Reproduce the check

From the skill directory run `python -IS scripts/check.py --input assets/good.json --json`. Row and column sums of a 2 × 2 field with B = Aᵀ give rank 3. The two fields differ by distance 2 with equal projections. Repeat with [the altered input](../assets/bad.json). Adding the identity to B breaks the weighted dot test. Expect `adjoint_mismatch`.

For rounded analytical comparisons allow an absolute difference of 10⁻¹⁰ plus 10⁻⁸ times the reference magnitude. Integer counts are exact. Input tolerances control the actual decision. Set them from the experiment and discretization before interpreting real observations.

## Independent comparison

Compare PyLops dottest and DeepInverse LinearPhysics on the same geometry and inner products. Complex operators need a conjugate-transpose test outside this real kernel. Keep `pylops`, `deepinv` in separate environments and record versions, source units and input digests. External profiles are for planning only. No provider is installed, launched or verified by these examples.
