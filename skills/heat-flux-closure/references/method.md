# Heat flux closure

## Scope and units

Use k (W/m/K), length m, original boundary and cell-center K, volumetric source W/m³ and tolerance W/m². Order cells left to right.

Steady 1D uniform cells with half-cell boundary resistances and constant conductivity. Optional BYO CoolProp. Contact resistance and multidimensional transport are excluded.

## Calculation

Let h = L/N. Positive face heat flows right. Use q = k(Tleft − Tright)/h internally and double conductance on both boundaries. Check every qout − qin − sᵢh plus the total imbalance. For two equal cells in a unit-length slab, solve [[3,−1],[−1,3]]T = [800,600] at k = 1.

## Reproduce the check

From the skill directory run `python -IS scripts/check.py --input assets/good.json --json`. 400/300 K boundaries give centers 375/325 K and three equal faces at 100 W/m². Repeat with [the altered input](../assets/bad.json). Halving only the right RHS gives centers 337.5/212.5 K. Reusing the original 300 K boundary exposes a 600 W/m² discrepancy. Expect `flux_nonclosure`.

For rounded analytical comparisons allow an absolute difference of 10⁻¹⁰ plus 10⁻⁸ times the reference magnitude. Integer counts are exact. Input tolerances control the actual decision. Set them from the experiment and discretization before interpreting real observations.

## Independent comparison

Use CoolProp to check k at a documented state. Stop if property variation invalidates a constant k. Never infer wall closure from a solver residual alone. Keep `coolprop` in separate environments and record versions, source units and input digests. External profiles are for planning only. No provider is installed, launched or verified by these examples.
