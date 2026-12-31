# Exact discrete sensitivity

## Scope and units

Supply labels, lexicographic full-factorial outputs for independent equiprobable 0/1 inputs, a reported first-order vector expected_first and atol. Optional terms carry seven SI exponents, positive scale and values.

Lexicographic full factorial outputs on independent equiprobable binary inputs. Optional SI additive terms and BYO SALib or Jacobian. Correlated inputs, extrapolation and sample confidence intervals require other models.

## Calculation

First compare dimensions (length, mass, time, current, temperature, amount, luminous intensity) and scaled sums. Enumerate Sᵢ = Var(E[Y|Xᵢ])/Var(Y) and STᵢ = 1 − Var(E[Y|X₋ᵢ])/Var(Y). Pair each bit flip for Morris mean absolute effect and population standard deviation. Constant output is inconclusive.

## Reproduce the check

From the skill directory run `python -IS scripts/check.py --input assets/good.json --json`. For y = x + 2z, [0,2,1,3] yields S = ST = (0.2,0.8), μ* = (1,2) and σ = 0. Repeat with [the altered input](../assets/bad.json). Adding seconds to metres invalidates the sum. Swapping factor columns while keeping labels gives sensitivity_order_mismatch. Expect `dimension_mismatch`.

For rounded analytical comparisons allow an absolute difference of 10⁻¹⁰ plus 10⁻⁸ times the reference magnitude. Integer counts are exact. Input tolerances control the actual decision. Set them from the experiment and discretization before interpreting real observations.

## Independent comparison

Record SALib design, seed, parameter order, second-order switch and intervals. Use Jacobian for a separate variance check only. Sampling error requires its own interval. Keep `salib`, `jacobian` in separate environments and record versions, source units and input digests. External profiles are for planning only. No provider is installed, launched or verified by these examples.
