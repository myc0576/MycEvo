# Element and enthalpy balance

## Scope and units

Supply element counts by species, atomic masses (g/mol), signed amounts ν (mol), formation enthalpies (J/mol), cp (J/mol/K), initial K and molar tolerance. Products are positive.

Rows are elements, columns are species. Positive nu denotes products. Optional BYO Cantera. Constant heat capacities and fixed products exclude dissociation and equilibrium changes.

## Calculation

r = Aν, Δm = Mᵀr and ΔH = hᵀν. Use C = Σνᵢcpᵢ over products only, then T = T₀ − ΔH/C. Test max |rᵢ| against atol_mol before interpreting the temperature.

## Reproduce the check

From the skill directory run `python -IS scripts/check.py --input assets/good.json --json`. CH₄ + 2 O₂ → CO₂ + 2 H₂O gives zero residual, −100 kJ, 100 J/K and 1300 K from 300 K. Repeat with [the altered input](../assets/bad.json). Lowering water to 1 mol leaves H and O deficits of 2 and 1 mol. Expect `element_imbalance`.

For rounded analytical comparisons allow an absolute difference of 10⁻¹⁰ plus 10⁻⁸ times the reference magnitude. Integer counts are exact. Input tolerances control the actual decision. Set them from the experiment and discretization before interpreting real observations.

## Independent comparison

Hash the local mechanism and record the phase. Compare Cantera HP equilibrium at matched pressure, feed and enthalpy. Keep this synthetic heat table separate from equilibrium predictions. Keep `cantera` in separate environments and record versions, source units and input digests. External profiles are for planning only. No provider is installed, launched or verified by these examples.
