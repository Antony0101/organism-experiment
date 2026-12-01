# Final implementation verification

Verified 1 December 2026 (UTC). Package version **0.1.0**. This handoff covers
Steps **185–194**, completed in order with a check and progress entry at each
boundary. The complete plan contains **194 steps**. Statuses below cover the
stated local checks; the unverified paths and known limits remain part of this
handoff.

The final fresh environment passed **1,834 tests with no skips**, and the final
physical-input harness passed **29/29 checks**. Both fresh core-only and
all-extras editable installs passed. Engine performance improved in the measured
demo workload; viewport marker rendering improved with identical pixels. Three
independently retained pre-change simulation states match the final code exactly.

No commit, push or external publication was performed. All 203 baseline source,
test and documentation files remain present; existing dirty work and the git
index were preserved. [Workspace audit](workspace_audit.json) identifies this
batch's changed and added files.

## Checklist from BLUEPRINT §13.4

[The exact requirements and observed evidence](final_checklist.json) are retained
as JSON. Rows 21–23 were recorded NOT RUN at Step 193, then reviewed during this
handoff. The functionality listed as NOT RUN below remains unverified.

| # | Check | Status | Observed evidence |
| --- | --- | --- | --- |
| 1 | Record versions | PASS | [Development versions](pip_versions.txt), [fresh versions](full_versions.txt), [Python](full_python_version.txt). |
| 2 | Fresh editable installs | PASS | [Commands/results](install_verification.json), [core boundary](core_boundary.txt), [external-directory imports](fresh_imports.json). Both installs and pip check exit 0. |
| 3 | Full suite | PASS | [Fresh full suite](final_tests.txt): **1,834 passed in 36.31s, zero skips**, including 20 native GUI scenarios. |
| 4 | README examples | PASS | [README](readme_tests.txt): 14 tests passed, including all 13 runnable programs; [independent docs check](docs_verification.json): 88/88 programs passed. |
| 5 | Determinism and continuation | PASS | [356 focused tests](model_contract_tests.txt) include determinism/save-load continuation; [independent before/after comparison](perf_state_comparison.json) passes for 3 seeds × 200 steps. |
| 6 | 300-step ecosystem PNGs | PASS | [Command output](final_demo.txt): exit 0, tick 300, population 472; [PNG](final-demo/final.png) plus 13 periodic frames. |
| 7 | Toxin demo | PASS | [Output](final_plugin.txt): survivors 20,17,17,17,17,17,16 at ticks 0..60, every 10 ticks. |
| 8 | Config demo and recipe | PASS | [Demo](final_config.txt): population 60→104 at tick100; [recipe](config_build.txt): 80×80 world, 60 entities. |
| 9 | Three benchmarks + profile | PASS | [Before](bench_before_perf.txt), [after](bench_after_engine.txt), [before profile](bench_profile_before.txt), [after profile](bench_profile_after.txt); machine and versions included. |
| 10 | Engine import boundary | PASS | [AST + fresh-process audit](contracts_audit.json): 45 files, import blocker and engine step passed; fresh core has no graphics packages. |
| 11 | RNG/hash audit | PASS | [Audit](contracts_audit.json): no global draws/random imports/builtin hash calls; two explicit seeded default_rng constructors allowed. |
| 12 | Every command roundtrip | PASS | [Mapping](contracts_audit.json): all 27 public concrete commands have direct roundtrip tests comparing fingerprint **and** store order; runtime tests passed. |
| 13 | Play/Stop + edit guard/history | PASS | [Focused tests](model_contract_tests.txt) cover snapshots, edit guards and history; [real input](editor-capture/editor_verification.txt) also checks exact restore. |
| 14 | Embedded/sidecar scene roundtrip | PASS | [Focused tests](model_contract_tests.txt) include scenes, sidecars, session files and workflow; final suite passed. |
| 15 | Demo project lifecycle | PASS | [Focused tests](model_contract_tests.txt) include test_demo_project.py; [capture](editor-capture/editor_verification.txt) opens 62 entities and verifies Play/Stop. |
| 16 | Plugin reload and rollback | PASS | [Focused tests](model_contract_tests.txt) cover live migration, retained entities, failed-reload rollback and logging. |
| 17 | Native GUI smoke | PASS | [20 native scenarios](step191_gui_tests.txt) passed, then all 20 passed again inside the final fresh suite with no skips. |
| 18 | Real X11 input harness | PASS | [Final transcript](editor-capture/final-run.txt), [generated JSON](editor-capture/editor_verification.json), [readable results](editor-capture/editor_verification.txt): **29/29 PASS**. |
| 19 | Inspect screenshots | PASS | [Inspection notes/hashes](screenshots_inspected.json): all six final 1600×900 application-only PNGs opened and inspected. |
| 20 | List unverified paths | PASS | [Harness omissions](editor-capture/editor_verification.json) and the explicit NOT RUN list below distinguish physical-input coverage from model/callback coverage. |
| 21 | Claims attached to evidence | PASS | Each result links its observed transcript/data; [final checklist](final_checklist.json) retains the exact 23 requirements and detailed evidence. |
| 22 | List deviations | PASS | Implementation and environment deviations are listed below. |
| 23 | Retain known gaps | PASS | Section 11 limits and the two requested retained warts are listed below. |

## Commands and environments

[Installation commands/results](install_verification.json),
[model/demo/documentation commands](verification_commands.json), and
[baseline commands](phase189_commands.json) retain exact argument arrays and
outputs. Commands ran from the repository root except the explicitly recorded
[external-directory import checks](fresh_imports.json).

```bash
.venv/bin/python out/verification_tools/install_check.py
.venv/bin/python out/verification_tools/checklist_runs.py
env PATH="/tmp/simworld-gui-tools/bin:$PATH" LIBGL_ALWAYS_SOFTWARE=1 /tmp/simworld-final-full-aw3t_zlq/bin/python -m pytest -o addopts='' tests -q
env PATH="/tmp/simworld-gui-tools/bin:$PATH" LIBGL_ALWAYS_SOFTWARE=1 /tmp/simworld-final-full-aw3t_zlq/bin/python examples/editor_capture.py
.venv/bin/python out/perf_before_source/phase10_probe.py compare --before out/perf_before_state.json --after out/perf_after_state.json --output out/perf_state_comparison.json
```

The test and capture outputs were redirected to final_tests.txt and
editor-capture/final-run.txt. Retained helpers live in
[verification_tools](verification_tools) and the measured source's
[phase10_probe.py](perf_before_source/phase10_probe.py). A rerun of the install
helper creates new temporary environments; use its generated
[fresh_environments.json](fresh_environments.json) for their paths.

| Environment | Versions |
| --- | --- |
| Performance/state proof and development checks | Python 3.12.3, NumPy 2.5.4, simworld 0.1.0 |
| Fresh all-extras suite/capture | Python 3.12.3, NumPy 2.5.5, pytest 9.2.0, Dear PyGui 2.3.1, pygame 2.6.1, pip 24.0 |
| Fresh core | Python 3.12.3, NumPy 2.5.5, simworld 0.1.0; Dear PyGui/pygame absent |
| [GUI tools](gui_tools_versions.json) | Xvfb 21.1.12, xdotool 3.20160805.1, software OpenGL on Linux/WSL2 |

Machine: AMD Ryzen 5 5500U with Radeon Graphics, 12 logical/affinity CPUs,
Linux 5.15.167.4-microsoft-standard-WSL2 x86_64, glibc 2.39. These details and
all raw repeats appear in the benchmark files. Python/NumPy versions were
matched within each before/after state comparison. No cross-version state
identity is asserted.

## Measured changes

The pre-change source was copied **before** optimization into
[perf_before_source](perf_before_source). Its [65-file SHA256 manifest](perf_before_source/source_manifest.json)
is checked by the retained runner before importing that source. Only allowlisted
source/example/configuration files were copied; virtual environments, .git,
credentials, symlinks and unrelated user documents were excluded.

The engine profile identified full-grid terrain passability gathers as the
largest internal-time hotspot: 0.911 seconds of a 2.692-second cProfile run.
SeekField now asks passable_grid(region) for its local slices. Each decision
reads current terrain data and definitions, preserving mutations between
sequential decisions and the same RNG calls. Four slice tests failed before the
new argument was implemented; they then passed with edge, sparse/unknown ID,
mutation, strided and empty-region cases.

Default benchmark: 200×200, 1,000 initial entities, seed 7, 20 warmup steps,
200 measured steps, three fresh-world repeats. Construction/warmup excluded.

| Scenario | Before median steps/s | After median steps/s | Interpretation |
| --- | ---: | ---: | --- |
| demo | 21.29 | 37.80 | About 1.78× throughput in this run |
| walkers | 52.26 | 52.21 | Unchanged within observed noise |
| fields | 842.50 | 857.11 | Small variation in a short control workload |

Lookup internal time fell to 0.069 seconds in the corresponding after profile.
Timing samples are local observations and have no fixed pass threshold.

Viewport profile: marker stamping used 0.252 of 0.572 seconds. A disk wholly
inside the image now writes directly; clipped disks and rings use the original
clipping calculation. Twenty-four independent circle-mask cases passed before
and after the change, including half-pixel rounding and image edges.

| 990×628 viewport, 1,000 entities | Before median ms/render | After median ms/render |
| --- | ---: | ---: |
| terrain | 13.26 | 13.29 |
| markers | 41.44 | 25.74 |
| overlay + markers | 44.53 | 30.17 |

[Raw viewport timing/profile data](viewport_after.json) retain all three samples
per case. [Image/texture/state comparison](viewport_comparison.json) and
[direct NPZ array equality](viewport_pixel_equality.json) passed for all cases.
Original and final RGBA arrays remain in viewport_before.npz/viewport_after.npz.
Frame throttling and texture resize gates were preserved.

The [before state](perf_before_state.json) and [after state](perf_after_state.json)
retain full fingerprints, component-store order and explicit PCG64 state, rather
than only hashes. They run the same 200×200 demo, 1,000 initial entities and
200 steps. [Every comparison passed](perf_state_comparison.json):

| Seed | Final population/tick | Fingerprint | Store order | RNG state |
| --- | --- | --- | --- | --- |
| 7 | 999 / 200 | Equal | Equal | Equal |
| 11 | 973 / 200 | Equal | Equal | Equal |
| 23 | 1126 / 200 | Equal | Equal | Equal |

The saved pre-change results were produced by the frozen source before editing
the hot loops. They were compared with final-code runs on the same versions.

## GUI evidence and fixes

The [29-check capture report](editor-capture/editor_verification.txt) uses actual
xdotool events under a private Xvfb display. Mouse buttons/hotkeys are held
through six rendered frames; each typed character is delivered between frames.
It invokes no widget callbacks or input-sensor replacements to claim real input.

Coverage includes select/drag, Ctrl+Z/Y exact restoration, wheel zoom, middle
pan, F framing, palette selection, a paint stroke with one-step undo, tabs,
F2/native rename typing, hierarchy drag/drop and undo, Position.x typing/undo,
Delete protection in a focused filter, Edit→Define component, Play/Stop exact
restore, and a typed bad Open that produces visible console errors.

Real input found defects missed by controlled callback checks. DPG sometimes
reports a focused parent group while an input is active; the shortcut guard now
checks native control focus/activity as well. Console auto-scroll needed new
content measurements across successive layouts; native tests now assert that
appended rows are visible. Console controls stay outside the scrolling child.
A dedicated native regression also checks Ctrl+D protection and that blurring
text restores shortcuts. All those checks passed in the final suite/capture.

All six final screenshots were opened and inspected. They show the fitted
terrain/organisms, restored painted cells, hierarchy/inspector, schema modal,
tick-zero state after Stop, and red failed-Open errors under visible console
controls: [startup](editor-capture/01-startup.png),
[paint undone](editor-capture/02-painted-and-undone.png),
[hierarchy](editor-capture/03-hierarchy-and-inspector.png),
[schema](editor-capture/04-schema-dialog.png),
[stopped](editor-capture/05-stopped.png),
[console error](editor-capture/06-failed-open-console.png).

### NOT RUN through physical input or on other platforms

- Inspector value widgets other than Position.x, including color/vector/choice edits.
- New terrain/layer, Save/Save As, New/Open project and recent-file menu entries.
- Schema Apply/Delete; plugin reload/create menus.
- Prefab spawn/capture by click, Shift multi-selection and cycle-rejected hierarchy drops.
- The complete interaction workflow at other window sizes; the suite separately checks native focus at 1280×720 and other layout/resize cases.
- High-DPI layouts, hardware OpenGL, Windows/macOS and Python versions other than 3.12.3; minimum supported dependency versions.
- Native window-manager close confirmation. File→Quit has a confirmation path; the window close button currently bypasses it.

Many omitted GUI paths have model or callback tests. The minimal pygame viewer's
full interaction workflow was not rerun for this final handoff; earlier viewer
verification is recorded in the progress log. No optional Browse picker exists.

## Changes and deviations

This batch changes the GUI input/console/launcher, adds editor/__main__.py and
tests/test_editor_cli.py, and adds examples/editor_capture.py. It updates native
GUI tests, terrain/SeekField/viewport code and their tests, README/developer
instructions, plan records and narrow .gitignore exceptions for this handoff and
capture result files. [The workspace audit](workspace_audit.json) lists exact
files. Pre-existing user changes were preserved; the index stayed unchanged.

Compared with the blueprint's reference narrative:

- Observed counts are 1,834 tests and 29 physical checks, rather than inherited reference counts of 260/27. These counts have different local scope.
- Real inspector numeric typing, Open-dialog typing and text-focus protection were exercised; the remaining paths are explicitly listed above.
- The local WSL Xvfb uses Linux abstract sockets because /tmp/.X11-unix is read-only. The display probe supports that transport. Temporary GUI tool wrappers live under /tmp/simworld-gui-tools and were not system-installed.
- DPG supports one context lifecycle per process in this application to avoid its observed native recreation crash. File dialogs use typed paths without Browse; native close does not invoke dirty confirmation.
- Optimization follows the fresh measured hotspots and retains full independent state/image evidence. It does not copy reference speed claims.
- No CI, linter/type-checker run, coverage measurement, licence selection or additional roadmap features were added.

One automatic display-approval review timed out during Step 190; its permitted
retry succeeded and all affected tests subsequently ran. No verification is
blocked by that timeout.

## Known limits retained from BLUEPRINT §11

- Pure-Python per-entity loops, a 2D grid and fixed dt; these performance runs use 1,000 initial entities. Larger scale and dedicated A* performance were not measured here.
- Terrain-only grid A* ignores entity obstacles and has no hierarchical search. SeekField is a local greedy policy and can get stuck at local maxima.
- Conflicts use seeded random order and immediate sequential effects, without simultaneous actions or priorities.
- Saves require registered JSON-compatible fields; unsupported resources can be omitted, component classes/code must be available on load, and anonymous brain callables cannot be saved.
- Registries are process-global, the engine is not thread-safe, and reproducibility is scoped to matched versions. System reads/writes declarations are descriptive.
- The pygame viewer is a minimal example. The editor has fixed layout, a 400-row hierarchy cap, one scene, manual non-undoable plugin reload and no watcher. Reload can clear history after class changes. Edits are disabled during play and Stop discards simulated changes.
- **Brain cache gap retained:** editing kind/params or restoring a snapshot can keep an already-built policy. Save and reopen the scene to rebuild it. Fixing this gap was outside the requested batch.
- **Absolute plugin path wart retained:** saved module options.file can contain a machine path, although loading uses plugin directories.
- Platform/input limitations are listed above. The repository has no chosen licence or CI configuration, and this handoff contains no coverage/linter/type-checker result.

## Keeping the evidence

All links refer to real local artifacts in out/. Large raw states (about 5.3 MB
each), the frozen source, PNGs and helper transcripts remain locally retained
under ignored out/ paths. Keep that directory with this handoff to preserve the
complete evidence. Narrow .gitignore exceptions expose this report, the final
checklist and generated capture result JSON/text for review; no files were staged.

[Plan index](../plans/README.md) and [progress log](../plans/progress.md) record
all step boundaries and the final phase gate. Future changes need their own
scope and checks.
