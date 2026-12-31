---
name: cad-mesh-quality
description: "Use for tetrahedral mesh orientation or CAD-to-mesh volume consistency. Check the claim against measured or synthetic inputs and report counterexamples."
license: Apache-2.0
compatibility: Python 3.10+ standard library. Optional MycEvo service and isolated external profiles.
metadata:
  version: "0.2.0-rc.1"
  skill-author: MycEvo
  domain: mechanical-cae
  tool_id: mechanics.cad_mesh_quality
  contract: "1"
---

# Oriented tetrahedral mesh

Are all linear tetrahedra positively oriented with the specified volume? Linear determinants cannot rule out higher-order inversion or contact problems.

## Inputs and offline controls

Use 3D coordinates, length_unit m, cm or mm and zero-based ordered tetrahedra. Optional volume_check compares expected_m3 against measured volume with atol_m3. See the [method and assumptions](references/method.md) before using field data.

Run [the checker](scripts/check.py) from this directory. To keep the check standalone, use Python's `-IS` flags. With MycEvo available, the default command also records a receipt in the current workspace.

```sh
python scripts/check.py --demo good --json
python scripts/check.py --demo bad --json
python scripts/check.py --input assets/good.json --json
```

- [Control](assets/good.json) exits 0 with `consistent_on_tests`. The origin and three positive unit axes give det J = 1, V = 1/6 m³, edge ratio √2 and no interior angle.
- [Counterexample](assets/bad.json) exits 3 with `contradicted` and `inverted_element`. Exchanging two node IDs gives det J = −1.

## Service workflow

With the Arsenal CLI available, check the plan for `mechanics.cad_mesh_quality`. Proceed only for an executable builtin. Set `RUN_ID` from the run response's `data.run_id` before verification.

```sh
inputs="$(cat assets/good.json)"
mycevo arsenal doctor --json
mycevo arsenal plan mechanics.cad_mesh_quality --inputs "$inputs" --json
mycevo arsenal run mechanics.cad_mesh_quality --inputs "$inputs" --json
mycevo arsenal verify "$RUN_ID" --json
mycevo arsenal replay "$RUN_ID" --json
```

## Stop conditions

BYO-Env profiles are `cadquery`, `freecad`, `gmsh`. Match CadQuery or FreeCAD dimensions against STEP units and the Gmsh element ordering. Avoid unknown macros. Never take absolute determinants to rescue a folded element.

Stop on invalid input or an inconclusive result (2), a requested external engine (4) or execution failure (5). Never substitute a local run for an external request. Report Evidence, Unknowns and Falsification together. A counterexample blocks the scoped claim. Every completed run stays `executed_unverified` pending review.
