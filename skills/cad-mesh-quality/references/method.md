# Oriented tetrahedral mesh

## Scope and units

Use 3D coordinates, length_unit m, cm or mm and zero-based ordered tetrahedra. Optional volume_check compares expected_m3 against measured volume with atol_m3.

Zero-based connectivity and a single length unit. Optional BYO CadQuery, FreeCAD or Gmsh. Linear determinants cannot rule out higher-order inversion or contact problems.

## Calculation

For each linear element compute det J = (p₁ − p₀)·[(p₂ − p₀) × (p₃ − p₀)]. Sum signed volumes det J/6 and measure longest/shortest edge ratio. For shared faces compute acos(|n·d|/(‖n‖‖d‖)) in degrees using centroid separation d. Stop on any nonpositive determinant.

## Reproduce the check

From the skill directory run `python -IS scripts/check.py --input assets/good.json --json`. The origin and three positive unit axes give det J = 1, V = 1/6 m³, edge ratio √2 and no interior angle. Repeat with [the altered input](../assets/bad.json). Exchanging two node IDs gives det J = −1. Expect `inverted_element`.

For rounded analytical comparisons allow an absolute difference of 10⁻¹⁰ plus 10⁻⁸ times the reference magnitude. Integer counts are exact. Input tolerances control the actual decision. Set them from the experiment and discretization before interpreting real observations.

## Independent comparison

Match CadQuery or FreeCAD dimensions against STEP units and the Gmsh element ordering. Avoid unknown macros. Never take absolute determinants to rescue a folded element. Keep `cadquery`, `freecad`, `gmsh` in separate environments and record versions, source units and input digests. External profiles are for planning only. No provider is installed, launched or verified by these examples.
