# Third-party notices

## Direct Runtime Dependencies

The [project metadata](pyproject.toml) declares six direct dependencies. Versions and licenses below come from the installed distributions in the macOS arm64 source test environment on 2026-12-31. A fresh installation can resolve different versions.

| Distribution | Requirement | Observed version | License metadata |
|---|---|---|---|
| PyYAML | ≥6.0 | 6.0.4 | MIT |
| FastMCP | ≥2.0 | 4.2.9 | Apache-2.0 |
| Typer | ≥0.12 | 0.29.3 | MIT |
| Rich | ≥13.7 | 15.0.0 | MIT |
| jsonschema | ≥4.18 | 4.26.0 | MIT |
| packaging | ≥23 | 26.4 | Apache-2.0 OR BSD-2-Clause |

The standalone `python -IS` skill checks use only the Python standard library. The table covers the installed MycEvo runtime. Regenerate the full inventory, including transitive dependencies and applicable upstream notices, for the actual build before release approval.

## Optional Isolated BYO Scientific Engines (Not Bundled)

None of these engines or SDKs ships in the MycEvo distribution. Users supply separate installations and communicate through independent processes, exported files or external interfaces. The [environment declarations](src/mycevo/arsenal/specs/environments/core.json) and [bridge examples](docs/integrations/arsenal/README.md) describe discovery and protocol boundaries. The wheel includes five [adapter declarations and a fixed worker](docs/release/RELEASE_NOTES_v0.2.0-arsenal-mvp.md) for isolated execution. The live checks used DeepInverse 0.5.0 with PyTorch, Mitsuba 3.9.1 in scalar mode, CoolProp 8.2.0, Cantera 3.2.0 with gri30.yaml and Jacobian 0.23.0 / MCP 2.2.0 with SymPy and SciPy. These dependencies belong to the separate engine environments. Keep the Jacobian MCP pin separate from the host FastMCP dependencies. Other profiles have no live results in this release.

The links identify upstream source snapshots used for this inventory. Check the installed version and any separate terms for data, mechanisms, solver backends, plugins, model weights and parameters.

| Engine or project | Profile | License at reference | Interface or data |
|---|---|---|---|
| [morluto/jacobian](https://github.com/morluto/jacobian/blob/4ce5f9353943/LICENSE) | `jacobian` | MIT | Exact rank and Gram trace, offline variance mapping |
| [open-PASO/openPASO](https://github.com/open-PASO/openPASO/blob/02ba3fd22dfd/LICENSE) | `openpaso` | MIT | Exported solver reports |
| [ToolUniverse](https://github.com/mims-harvard/ToolUniverse/blob/5109af4a0bed/LICENSE) | `tooluniverse` | Apache-2.0 | Catalog metadata |
| [CoolProp](https://github.com/CoolProp/CoolProp/blob/baea174106fc/LICENSE) | `coolprop` | MIT | Property tables |
| [SALib](https://github.com/SALib/SALib/blob/8e50061f78a6/LICENSE.md) | `salib` | MIT | Sensitivity estimates |
| [POT](https://github.com/PythonOT/POT/blob/f039aefe9a42/LICENSE) | `pot` | MIT | Distribution comparisons |
| [CadQuery](https://github.com/CadQuery/cadquery/blob/5d71e5f8fefd/LICENSE) | `cadquery` | Apache-2.0 | STEP geometry |
| [Cantera](https://github.com/Cantera/cantera/blob/7473f0364d7f/License.txt) | `cantera` | BSD-3-Clause | Reactor traces and equilibrium, retain additional rights notices |
| [PyBaMM](https://github.com/pybamm-team/PyBaMM/blob/7d3ca0b91092/LICENSE.txt) | `pybamm` | BSD-3-Clause | Electrothermal histories |
| [DeepInverse](https://github.com/deepinv/deepinv/blob/7a1b64fb529c/LICENSE) | `deepinv` | BSD-3-Clause | Forward and adjoint operators |
| [Mitsuba 3](https://github.com/mitsuba-renderer/mitsuba3/blob/a000d03bd0a5/LICENSE) | `mitsuba` | BSD-3-Clause | Absorption model |
| [OpenFOAM](https://github.com/OpenFOAM/OpenFOAM-dev/blob/ed319dbfccc9/COPYING) | `openfoam` | GPL-3.0-or-later | Mesh and flux exports |
| [OpenPIV](https://github.com/OpenPIV/openpiv-python/blob/fd1fe5edd1b5/pyproject.toml) | `openpiv` | GPL-3.0-only | Velocity snapshots |
| [PyLops](https://github.com/PyLops/pylops/blob/2924165663f8/LICENSE.md) | `pylops` | LGPL-3.0 | Linear operators |
| [DOLFINx](https://github.com/FEniCS/dolfinx/blob/afda4a8406d3/README.md#license) | `dolfinx` | LGPL-3.0-or-later | Assembled matrices |
| [FreeCAD](https://github.com/FreeCAD/FreeCAD/blob/8ab45fedaa85/LICENSE) | `freecad` | LGPL-2.1 | Geometry, component terms vary |
| [Gmsh](https://github.com/live-clones/gmsh/blob/122b00ddc4b2/LICENSE.txt) | `gmsh` | GPL-2.0-or-later with exception | MSH mesh, review the specific exception |

## Other references and release review

[LICENSE.CANDIDATE.md](LICENSE.CANDIDATE.md) reproduces the n8n Sustainable Use License 1.0 section for historical review. See [provenance](docs/release/license-provenance.md). This reference includes no n8n code. MycEvo ships under [Apache-2.0](LICENSE).

Review ownership and provenance of ResearchLoop-derived files before public staging. The [allowlist](docs/release/public-file-manifest.yaml) controls export. Technical checks alone cannot grant legal approval.
