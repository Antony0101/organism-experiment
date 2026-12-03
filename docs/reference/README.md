# Developer reference PDF

Open [simworld-developer-reference.pdf](../simworld-developer-reference.pdf) for
the dated implementation snapshot identified in its cover and verification
record. Its concepts, worked examples and API catalog predate subsequent Editor
v2 work. The Markdown chapters include later contract updates; the
[desktop developer guide](../developer-guide.md#optional-native-desktop-application)
documents the implemented independent desktop windows and current workflows.

## Contents and source

| Source | Coverage |
| --- | --- |
| [Overview](00-overview.md) | Vocabulary, architecture, reading signatures and a first program |
| [Core](01-core.md) | ECS, components/registries, World, systems, scheduler, events and commands |
| [Simulation](02-simulation.md) | Layers, terrain, spatial queries, brains, actions, modules, A*, path caches, generation and rendering |
| [Persistence/editor](03-persistence-editor.md) | World/scene/project files, recipes, plugins, history, snapshots, schemas and session/viewport APIs |
| [Generated API catalog](04-api-reference.md) | Constructors, public methods/properties, fields, constants, import maps and source locations |
| [API inventory](api-inventory.json) | Machine-readable signatures, runtime/source versions and source-file hashes |
| [Example verification](example-verification.json) | Actual standalone Python example outcomes |
| [PDF verification](pdf-verification.json) | Artifact hash, page/bookmark counts, text and page-bound checks |

The catalog covers 44 modules, 144 classes, 97 functions, 415 declared public
methods/properties and 247 dataclass fields in this snapshot. Inherited methods
are documented at their defining base. Private helpers, generated equality/repr
methods and imported third-party interfaces are excluded. Public-by-convention
helpers are included without enlarging the advertised package stability contract.

The `api-notes-*.json` files provide reviewed explanations for methods that have
no source docstring. Keep those notes aligned with the code when regenerating;
the builder rejects notes for nonexistent interfaces. Its runtime introspection
imports the engine/headless modules, but reads optional GUI signatures through
AST without creating a window or requiring Dear PyGui.

## Rebuild

Use the project's Python environment with NumPy installed. The PDF tools can
live separately in `/tmp`; they are not added to simworld's runtime dependencies.
These commands start from the repository root:

```bash
.venv/bin/python -m pip install --target /tmp/simworld-pdf-tools -r docs/reference/pdf-requirements.txt
.venv/bin/python docs/reference/build_reference.py --inventory-only
PYTHONPATH=/tmp/simworld-pdf-tools .venv/bin/python docs/reference/build_reference.py --render-only
PYTHONPATH=/tmp/simworld-pdf-tools .venv/bin/python docs/reference/inspect_reference.py
```

Generation uses the DejaVu Sans and DejaVu Sans Mono fonts installed under
`/usr/share/fonts/truetype/dejavu` in the recorded Linux environment. Adapt those
font paths for another host. Core API inventory and example checking need no PDF
libraries; `--inventory-only` still verifies examples unless `--skip-examples`
is supplied. Separating rendering from inventory keeps temporary PDF-tool
dependencies out of the simulation/example interpreter.

The build checks each fenced `python` example in a fresh subprocess and temporary
working/configuration directory, with this checkout on `PYTHONPATH`.
`python-fragment` and `python-signature` blocks are explanatory fragments, not
standalone programs. The independent inspector verifies source hashes, extracts
PDF text, checks bookmarks and text bounds, and renders representative pages
under `previews/` for visual inspection. Preview images are reproducible review
artifacts, not required for reading the PDF.

Runtime/source identity appears on the cover and in the inventory. Regeneration
after a source change requires reviewing the narrative too; accurate signatures
alone cannot keep prose semantics current. PDF metadata timestamps may differ
between builds, so byte-identical PDF output is not promised.
