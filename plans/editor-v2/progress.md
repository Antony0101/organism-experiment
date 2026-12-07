# Editor v2 implementation progress

This log records work against the [100-step roadmap](README.md). The original
[194-step progress log](../progress.md) remains the completed engine/editor
history. Record actual results here; old verification results are not a new
desktop frontend baseline.

**Current: EV2-001–100 complete (100/100; 0 remaining), 7 December 2026.**
Next: none — all 100 EV2 steps complete.
Changes and verification are recorded sequentially below.
The [inspector phase gate](inspector-phase-verification.json) passed
**3,161 tests, zero failures/skips, in 400.92s**, with 74 workflow assertion groups
across six native Qt probes. The phase probe includes seven earlier inspector
flows and ten additional flows. System-authoring steps follow the
[ownership contract](system-authoring-contract.md).

The [EV2-074–083 batch record](systems-batch-verification.json) passed
**3,362 tests, zero failures/skips, in 410.01s**, rerunning all six native probes
and their 74 assertion groups. It separately labels the schedule/source layout
captures as offscreen Qt evidence; native system authoring remains EV2-087.

Earlier entries and verification files retain their dated results and next-step
statements; each is a historical snapshot rather than current source coverage.

## EV2-001 — Record the v2 starting point

**Status: complete.** 1 December 2026 (Asia/Kolkata).

### Repository and environment

- Starting commit: `de0ec2c68255c357b5d1bd15fbb029bc85c34a30` (`added docs'`).
- `git status --short --untracked-files=all` was empty before this step. There
  were no tracked deletions or user edits to distinguish/restore. No legacy
  files were recovered, and no commits, dependency or runtime changes were made.
- Python 3.12.3, NumPy 2.5.4, pytest 9.2.0 and Dear PyGui 2.3.1 are available in
  `.venv`. PySide6 and Pillow are not installed there.
- Host: Linux x86_64, WSL2, glibc 2.39. `DISPLAY=:0` and
  `WAYLAND_DISPLAY=wayland-0` exist, but sandbox access to the display is denied.
- Xvfb, xvfb-run, xdotool, xrandr, xwininfo, glxinfo and wmctrl are absent from
  the current PATH. Earlier disposable Xvfb/xdotool binaries exist under
  `/tmp/simworld-gui-tools`; they were discovered, not treated as verified native
  desktop infrastructure. Physical monitor arrangement/DPI is not established.

### Fresh checks and results

1. `.venv/bin/python -m pytest tests -q` — exit 0; the fresh collection is
   **1,834 tests: 1,814 passed and 20 skipped**. The existing addopts plus `-q`
   suppress the aggregate success summary; collection was independently checked.
2. `.venv/bin/python -m pytest --collect-only -q --override-ini=addopts=` —
   **1,834 tests collected**, exit 0.
3. `.venv/bin/python -m pytest tests/test_editor_gui_smoke.py -ra` —
   **20 skipped**, exit 0. All report `X display unavailable: PermissionError:
   [Errno 1] Operation not permitted`; these checks are **NOT RUN**, not PASS.
4. Fresh Python process importing `simworld`, `EditorSession`, `store_order` and
   `world_fingerprint`: an 8×6 seeded World completed Play/advance/Stop with the
   same fingerprint/store order. No PySide6, Dear PyGui or pygame module was
   imported. **PASS.**
5. Runtime module/version/tool discovery and `pip show PySide6` confirmed the
   environment above. The latter reports package not found, as expected.

### Observed implementation baseline

- The current frontend has one Dear PyGui context and one OS viewport. Its frame
  loop calls one session's bounded `advance`; internal panes are not independent
  desktop windows. The current optional extra/launcher still targets DPG.
- Reuse the headless session, validated commands/history, presentation models,
  software renderer/camera/picking and unsubscribe callbacks.
- Session notifications are synchronous topic strings and can occur inside a
  transaction. There is no shared window registry, revision/epoch, detached
  draft-conflict coordinator or reentrancy barrier yet.
- Native close bypasses the old File→Quit dirty decision. Unapplied form/source
  drafts are not included in the session's dirty token.
- Brain kind/params edits deliberately retain cached policies in current code
  and tests. Leave that contract unchanged until EV2-024–026.
- Schema commands cover live stores and global registration, without migrating
  prefab dictionaries. The first native forms must reject unsupported affected
  prefabs until migration support is delivered.
- System editing currently supports enabled/numeric order, and module enabled
  flags. Stage/frequency persistence and source drafting belong to later steps.
- Main regression areas inspected: session/history/play/snapshots, fields/schema,
  project/files/plugin reload, viewport/models and the existing DPG subprocess
  suite. A read-only independent architecture audit confirmed these boundaries.

### Scope and review

Changed the new v2 progress record and roadmap status only. No new tests are
needed for a baseline-recording step; the direct checks above provide evidence.
The old 194 completed checkboxes remain untouched. Missing native/display checks
will be resolved or recorded explicitly during the host prototype step.

**Next:** EV2-002 — Define independent-window workflows.

## EV2-002 — Define independent-window workflows

**Status: complete.** User selected the EV2-001–023 native desktop milestone as
the implementation batch, completing/verifying each step separately.

- Added [workflow-contract.md](workflow-contract.md): five independent native
  roles and multi-monitor movement, singleton editor lifetime, one session/history/
  owner thread/timer, instance-versus-type selection, action ownership, draft
  identity/base comparison, refresh batching, mode/entry rules and local/global
  close/save decisions. Existing limitations retain their owning later steps.
- Recorded ten concrete native acceptance cases. Internal panels, offscreen-only
  checks and copied simulations cannot satisfy independent desktop acceptance.
- Reviewed session transaction notifications, advance/play/step/adoption and the
  old frontend's close/replacement methods. A read-only independent review
  confirmed the contract and identified three refinements: Step must resolve
  drafts on preview entry; failed saves preserve prior dirty state; durable
  *scene* edits, not Python-file writes, belong to scene history. All were fixed.
- Added explicit history-seal boundaries for separate Enter/Apply commits so
  existing field-command merging cannot join unrelated user actions.
- Direct checks: Markdown links resolve; contract sections cover native ownership,
  selection/history, drafts/epochs, modes, local/global close, Save/Reload,
  deferred schedule/source features and honest native evidence. `git diff --check`
  passes. No artificial unit tests or future native code were added for this
  specification step; EV2-001's fresh suite remains the runtime baseline.

**Next:** EV2-003 — Prototype a native desktop host.

## EV2-003 — Prototype a native desktop host

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Added tools/desktop_host_probe.py with disposable sample data. Verified PyPI wheel SHA-256; installed Qt only into /tmp. PySide6/Qt 6.12.1 on Python 3.12.3: authenticated private X11 display, five external native handles, independent movement, auxiliary close/reopen, cancelable Qt close, focused QTest text, detached RGBA image and unchanged world fingerprint/store order PASS. Screenshots inspected; fresh report out/editor-v2/host-probe/result.json. Offscreen is deliberately rejected. Physical dual-monitor, mixed-DPI, Wayland, Windows and macOS NOT RUN. Prototype is feasibility evidence, not shared editing/physical keyboard acceptance. Temporary Ubuntu X11 libraries were extracted without system installation.

**Next:** EV2-004.

## EV2-004 — Choose the host and transition boundary

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Selected Qt Widgets based on the observed native prototype; recorded tested/supported versions, optional desktop extra, launcher transition, maintenance cost and platform limits in host-decision.md. Core NumPy-only dependencies, no GUI import from core/session, and unchanged DPG launcher checked in a fresh process: PASS.

**Next:** EV2-005.

## EV2-005 — Reuse GUI-independent action adapters

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Reused existing pure gui_model/inspector adapters and added only native text parsing and mode availability in desktop_model.py. Exact full-width IDs, JSON, finite numeric validation, mode state and fresh headless imports verified; existing field and DPG model regressions PASS (88 selected tests). No widget calls moved into engine/session.

**Next:** EV2-006.

## EV2-006 — Create the native application controller

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Added optional desktop launcher, one application/controller/session, one parent-owned 33ms timer, bounded advance, mode/history toolbar, guarded operations and batched refresh after transaction completion. Headless controller tests (clock bound, one history, complete notifications, rejected reentrancy) and Qt widget mode/Step/Restore test PASS; launcher help works without Qt. Widget tests are offscreen API evidence; native five-window gate remains EV2-023.

**Next:** EV2-007.

## EV2-007 — Display the existing viewport renderer

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Connected the existing RGBA renderer through a detached QImage copy. Camera, render size and pointer rectangle use Qt logical pixels; Qt performs physical backing-store scaling (DPR does not multiply model coordinates). Tests verify retained RGB/orientation after array overwrite, resize dimensions and unchanged fingerprint/store order; viewport and Qt regressions PASS (52 selected tests). Physical mixed-DPI remains NOT RUN.

**Next:** EV2-008.

## EV2-008 — Route native viewport input

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Routed native select/Shift-select, drag, paint/spawn, middle/Space pan, cursor zoom and viewport-only keyboard controls through existing session/camera APIs. Pointer capture settles on release outside, Escape, focus/hide/resize, tool switch and zoom. Incremental gesture calls preserve history merging; finishing seals it. Qt routed drag/undo/release/Escape plus existing stroke/tool regressions PASS (7 tests). Physical held-input evidence is reserved for EV2-023.

**Next:** EV2-009.

## EV2-009 — Open an Entities desktop window

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Added independent singleton Entities window, searchable hierarchy rows, exact decimal full IDs in Qt data, shared multi-selection and cross-window Edit menu. Viewport/list use the same session selection. Qt selection/search/close-reopen and hierarchy regression tests PASS (16 tests); no extra session/timer created.

**Next:** EV2-010.

## EV2-010 — Add entity lifecycle controls

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Added Create/Duplicate/Rename/Parent/Delete controls using existing session commands and complete captured IDs. Cycle/stale validation remains in model commands; Edit-only controls share mode. Native widget lifecycle, rejected parent cycle without history change, deletion/cross-window Undo and mode locks plus entity regressions PASS (48 tests).

**Next:** EV2-011.

## EV2-011 — Edit component instances in Entities

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Added reusable explicit Enter/Apply value rows and entity component instance forms, constructor JSON add and instance-only remove. Field parsing reuses adapters; Parent edits route cycle-checked reparent commands. Typed invalid values stay visible; mode guards and command validation remain authoritative. Position edit/Undo/NaN rejection and removal-with-definition-preserved plus component regressions PASS (54 tests).

**Next:** EV2-012.

## EV2-012 — Open a Components desktop window

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Added independent Components catalog with Python/user ownership, required/default/type/constraints/metadata/docs, live-store and prefab counts, and explicit read-only Python source viewer. Type selection does not change shared entity selection. Qt ownership/count/selection tests and all current native widget contracts PASS (7 tests).

**Next:** EV2-013.

## EV2-013 — Draft user component definitions

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Added detached user-schema forms for names/category/docs, typed field rows, JSON defaults/choices, bounds and tooltips. Whole-form validation occurs without registration; Apply emits a validated draft for the next command-wiring step. Existing Python-owned types cannot enter the user-schema edit form. Draft read/Cancel leaves registry/history unchanged; schema and Qt tests PASS (33 tests).

**Next:** EV2-014.

## EV2-014 — Apply component definitions safely

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Connected schema Apply/Delete to existing reversible commands with read-only conservative migration preflight. Reject Python ownership, populated field removal, values failing new constraints, nonzero reference defaults, stale carried references and all affected scene/project prefabs (including shadowed disk prefabs). Added fields with valid defaults migrate and undo correctly. Draft is retained on rejection; delete confirms live count. Initial test expectation used the wrong exception subclass, corrected to SchemaError; all 37 selected tests now PASS.

**Next:** EV2-015.

## EV2-015 — Open a Systems desktop window

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Added independent Systems window with full scheduler sequence including disabled/module-gated definitions, stage/order/module/frequency/registration metadata, docs, source identity and explicitly labeled reads/writes declarations. Stage/every remain read-only. Corrected test assumptions to include the built-in spatial_sync system; widget and inspector tests PASS (15 tests).

**Next:** EV2-016.

## EV2-016 — Edit supported system configuration

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Added undoable enabled/numeric-order and module-enabled forms. Displayed scheduler order and gates follow actual model configuration; stage/every are explicitly read-only. Widget tests run deterministic systems before/after order edit, Undo and disable. Existing system/world command and scene persistence regressions also PASS (35 selected tests).

**Next:** EV2-017.

## EV2-017 — Link system source and reload

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Systems now opens source explicitly in a read-only viewer and exposes loaded-plugin reload plus bounded session diagnostics. UI explains execution, incompatible history clearing and external side-effect rollback limits. Reload emits code invalidation for all views. Actual source-view/no-execution and invalid-plugin rollback diagnostics tested; plugin/session and widget tests PASS (15 tests).

**Next:** EV2-018.

## EV2-018 — Open a World desktop window

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Added independent World window with project/scene/runtime identity, editable settings and supported JSON resources using current validated commands. Dimensions/reserved or non-JSON resources are read-only; seed explicitly affects future draws, not regeneration. Widget setting/resource edit/Undo/protection and world/inspector regressions PASS (36 tests).

**Next:** EV2-019.

## EV2-019 — Edit layers and terrain in World

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Added World tabs for layer metadata/properties and terrain definitions, JSON definition dialogs, shared layer/terrain palette, brush shape/mode/value/radius, and view-only overlay toggle. Existing layer shapes/dtypes and terrain IDs remain protected; terrain props explicitly merge. Painting stays in shared viewport. Fixed an insertion-context mistake before validation; all layer/terrain/brush/atomic rejection and existing regressions PASS (36 selected tests).

**Next:** EV2-020.

## EV2-020 — Synchronize native views safely

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Added document epochs, revisions/publication sequence and stable per-target binding identities. Restore/replacement invalidates world bindings; component/class/function identities and base-value checks reject stale drafts while unrelated edits preserve typing. Notifications publish once after complete commit/rollback; refresh reentrancy blocked, one app subscription fans out and destroyed editor entries disconnect. Tests cover rollback, epochs, unrelated edits, conflicting value and full-ID reuse rejection. Independent review also fixed choice-value conversion, primary click order, selected component button availability and overlay-setting preservation/numeric guard. All 21 desktop model/controller/widget tests PASS.

**Next:** EV2-021.

## EV2-021 — Coordinate drafts and document actions

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Added shared pending-draft registry, preserved field widgets across selection changes, explicit per-field Discard, schema base/epoch validation and singleton schema draft ownership. Global Save/Save As/Save All review/New/Open/Quit collect decisions before applying; Cancel leaves model/drafts/mode/snapshot intact. Batch Apply validates first and runs in one reversible transaction. Play and Step-from-Edit resolve drafts. Modal decisions suspend the one timer and reset elapsed time; preview saving requires explicit Stop/Restore. Failed saves preserve dirty state. Local close resolves only that role. View-refresh failures are logged separately from successful model edits. Desktop/controller/file regressions PASS (28 tests).

**Next:** EV2-022.

## EV2-022 — Manage desktop window lifetime and placement

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Added Window menus in every native role with singleton show/raise/reopen and reachable Reset Layout. Per-role geometry/visibility persist in QSettings, disconnected/off-screen placements fall back to an available screen; layout changes preserve drafts/history. Application shortcut routing respects text focus, supports cross-window Undo/Redo and correct Ctrl+Shift+Z. Mode guards disable history menus. Singleton/listener/layout/draft/text-focus tests and desktop regressions PASS (23 tests). Exact Wayland placement and physical monitors remain NOT RUN.

**Next:** EV2-023.

## EV2-023 — Verify the native-window foundation

**Status: complete.** 2 December 2026 (Asia/Kolkata).

Completed the native desktop foundation. Full suite on authenticated isolated X11: 1,864 passed, no skips, in 54.80s, including all retained DPG smoke cases and the new native subprocess gate. Final standalone installed-Qt gate passed all 12 workflow checks with xdotool held keyboard/pointer events and actual WM_DELETE_WINDOW messages: handles/movement/shared selection, instance edit and cross-window Undo, text guards, capture/release/Escape, schema Apply, system/world edits, auxiliary lifetime, palette/painting/Undo, reversible modes/main close Cancel, failed Save and persisted scene reopen. Recorded versions/screens/DPR, screenshots and explicit NOT RUN physical multi-monitor/mixed-DPI/Wayland/Windows/macOS. Reviewed and fixed stale metadata rebinding, dotted names, brush synchronization, partial off-screen recovery and local validation feedback. Optional desktop extra installed in .venv; both launch help paths, pip check, fresh headless import boundary, invalid-target diagnostics and whitespace/compile checks PASS. Updated README/developer guide; original 194-step history and DPG launcher preserved. No future trust/source-authoring steps marked complete.

**Next:** EV2-024.

### Milestone evidence and handoff

- [Native verification JSON](native-verification.json): versions, native handles,
  per-workflow results, source SHA-256, full-suite command and explicit coverage limits.
- [Window captures](../../docs/artifacts/editor-v2-native.png): inspected contact
  sheet of the five actual native windows; individual originals are in
  `out/editor-v2/native-gate/`. This is not a monitor-layout proof.
- `.venv/bin/python -m pip install --no-cache-dir -e '.[desktop]'` completed;
  `.venv/bin/simworld-desktop --help` and module help pass, and `pip check` reports
  no broken requirements. A first offline build attempt lacked setuptools;
  normal isolated installation succeeded without changing NumPy or the DPG extra.
- Native tests used authenticated private Xvfb at 1800×1000, DPR 1, software GL,
  and temporary extracted X11 libraries. No host display settings or global
  system packages were changed. The actual gate invoked
  `.venv/bin/python tests/desktop_native_runner.py out/editor-v2/native-gate`
  inside that display. Generic reproduction: install Qt platform libraries,
  Xvfb/xauth/xdotool, then use xvfb-run or a working X11 DISPLAY.
- Native fixture failures were investigated, not skipped: negative input needed
  an xdotool argument terminator, and the bare X11 server required an explicit
  raise after focus before toolbar input. The final gate passed all 12 checks.
- Offscreen model/widget tests support stale target/full-ID reuse, atomic draft
  rejection, schema/prefab loss guards and metadata rebind behavior. They are
  not mislabeled as external-input coverage of every rejection branch.

At completion of this earlier batch, EV2-001–023 were complete and
EV2-024–100 remained unstarted. Later batch entries below supersede that status.

Final review added active table-delegate text to schema draft snapshots, preventing
local/global close from missing an uncommitted cell. Local/global Cancel and the
real X11 schema-cell close case pass. Type-selection Edit/Delete availability,
preview Apply guards, local error visibility and formatter changes after stale
Discard are covered. Final source-tree suite: **1,864 passed, zero skipped,
54.80s**; **12 native workflow checks passed**.

## EV2-024

**Status: complete.** 2 December 2026.

Specified authored configuration versus cached runtime state, lazy invalidation, detached history and Play/Stop semantics in policy-cache-contract.md. Actual baseline reproduction: RandomWalk configuration step 2 still requested movement length 0.0 after SetField. Contract includes GoTo and custom counting examples, RNG constraints and deepcopy limits. Read-only diff reviewed; no runtime changes in this step.

**Next:** EV2-025.

## EV2-025

**Status: complete.** 2 December 2026.

Added failing behavioral regressions (both failed against baseline), then lazy configuration stamps and immediate command invalidation. Nested direct params edits rebuild on next get_policy; equal/unrelated edits retain cache and construction does not consume RNG. Updated two obsolete cache-retention expectations. Focused policy/field/brain suite: 14 passed. Reviewed runtime/serialization boundary; policy stamps remain nonserialized.

**Next:** EV2-026.

## EV2-026

**Status: complete.** 2 December 2026.

History now restores detached before/after policy state, including merged configuration edits, and snapshot documentation states deepcopy support/limits. Added actual custom-counter and GoTo retry behavior checks, repeated Play/Stop state/RNG/store-order checks and rejected uncopyable-policy capture. Focused policy/field/state/session suite: 66 passed. Updated README/developer guide obsolete cache claims; historical evidence remains dated. Prepared redo copies before mutation for atomic rejection.

**Next:** EV2-027.

## EV2-027

**Status: complete.** 2 December 2026.

Centralized session save outcomes and dirty feedback, surfaced in every native window for Save/As and save-before-replacement. Dialog cancellation records canceled outcome; save failure retains current world/path/history and reports existing partial-write risk. Documented all multi-file boundaries and preference/source exclusions. Focused outcome/session-file/native-widget suite: 29 passed. Progress label repaints before synchronous disk work without processing reentrant input.

**Next:** EV2-028.

## EV2-028

**Status: complete.** 2 December 2026.

Added fsynced before/after-image journal, prepared/committed markers, root OS locking, validated roles/paths/hashes and repeatable recovery before complete project/schema/scene reads. Session and ProjectManager converge on one scene+NPZ+schemas/deletions+first-main metadata commit; clean identity updates afterward. Gzip/plain sidecar aliasing is guarded. Fault checks exercise every emitted boundary, ten real writer exits, interruption during rollback, active writer lock, corrupt-image refusal and first-save identity. Relevant save/schema/session suite: 93 passed. Process interruption verified on local POSIX; physical power loss, Windows and network filesystems not certified. Updated protocol documents cleanup diagnostics and platform limits. Review also completed frozen/callable/type-sensitive Brain regressions (86 broader policy checks passed).

**Next:** EV2-029.

## EV2-029

**Status: complete.** 2 December 2026.

Added the shared pending-decision barrier to auxiliary/schema draft close paths; native main and local close cannot nest decisions. Offscreen widget suite: 23 passed. Authenticated isolated X11 native runner: all 14 workflow checks passed, including actual WM_DELETE_WINDOW local Cancel for each of four editors, repeated closes during one shared decision, exact global Cancel preservation and final-editor lifetime. Original milestone report remains historical; fresh raw evidence is out/editor-v2/trust-native/result.json. Other OS/physical-monitor coverage remains NOT RUN.

**Next:** EV2-030.

## EV2-030

**Status: complete.** 2 December 2026.

Formalized one validated document-action entry point for native main Close, File Quit, New/Open and all scene-save variants; local editor close remains draft-only. Added parameterized tests for all four replacement/exit paths: Save failure and Cancel preserve world/path/token/selection/windows/drafts/Preview snapshot; retry after failure succeeds once and barriers reset. Shared Qt/controller/outcome suite: 36 passed. Actual native shared-close path was separately verified in029; no extra frontend or duplicate policy introduced.

**Next:** EV2-031.

## EV2-031

**Status: complete.** 2 December 2026.

Defined version1 detached recovery captures: fresh per-adopt document UUID stable across SaveAs, generation UUID/UTC time, scene+NPZ hashes, shape/dtype schema/plugin prerequisites and explicit coverage diagnostics. Capture does not execute Python or mutate tokens/manual paths. Tests verify distinct untitled identities, plugin disk-versus-loaded distinction, omitted/JSON-normalized resources, cache exclusion and Edit/gesture guards. Recovery format/session/controller suite:14passed. Startup discovery/restore/retention remain034–036.

**Next:** EV2-032.

## EV2-032

**Status: complete.** 2 December 2026.

Implemented immutable recovery generations and atomic current.json publication after durable scene/NPZ/manifest completion. Readers verify pointer identities/hashes, member bytes, archive keys/shapes/dtypes and bundle-local references without loading code. Per-document OS locks coordinate readers/writers; incomplete/orphan generations are ignored. Sixteen format/storage tests passed, including exception and real process exit at each of five boundaries, corruption/shape mismatch and symlink refusal. Previous generations remain for later retention work.

**Next:** EV2-033.

## EV2-033

**Status: complete.** 2 December 2026.

Added edit-only debounced AutosaveScheduler driven by the existing native timer. Tracks document/history/reload identity rather than preview revisions; postpones transactions, gestures, modal/busy work and retains pending authored state across Play/Pause/Stop. Writes recovery directly without clean/path/history/merge-seal/recents changes; manual save cancels pending work and failures retry with backoff. Native status surfaces recovery outcomes. Focused recovery/autosave/Qt/controller suite:59passed. Startup recovery discovery/restore/retention remain034–036. Broader final regression running separately.

**Next:** EV2-034.

### EV2-024–033 final regression and handoff

Full current suite on isolated authenticated X11: **1,925 passed, zero skips,
75.94s**, including retained DPG gates and the expanded **14-check native input
workflow**. Fresh [batch evidence](trust-verification.json) records source hashes,
versions, command, checks and limits separately from the original foundation
snapshot. The [current native capture](../../docs/artifacts/editor-v2-trust-main.png)
was inspected: document/mode/save/recovery status and viewport render correctly.
Focused recovery/autosave/Qt/controller checks: **59 passed**. Compile, launcher
help, headless import boundary, local documentation links and whitespace checks
passed. Runtime lock/journal/temp artifacts are ignored, preserving lock inode
lifetime. No original 194-step records or prior user implementation were restored.

**Completed this batch: EV2-024–033 in sequence. Overall: 33/100.**
**Next: EV2-034** (startup recovery discovery); EV2-034–100 remain unchecked.
Restore/dismiss UI, retention and the EV2-037 reliability phase gate are not
claimed complete. Physical monitor/other-platform/power-loss/network-filesystem
checks remain NOT RUN; synchronous large-scene autosave latency is a stated limit.

## EV2-034

**Status: complete.** 2 December 2026.

Added code-free recovery discovery and startup/File-menu native catalog showing per-document identity, scene/time/source/project and coverage limits. Corrupt, partial and symlink entries have explicit diagnostics; foreign names are ignored and inspection does not adopt data. Discovery/storage/native-widget suite:47passed. Restore/Dismiss follows035; no future actions exposed early.

**Next:** EV2-035.

## EV2-035

**Status: complete.** 2 December 2026.

Added explicit Restore/Dismiss/Keep choices and detached recovery preparation from validated NPZ bytes. Candidate metadata and all four global registration maps are isolated until adoption; failures preserve current world/history/selection/mode/Preview snapshot. Recovered data is dirty with a fresh identity. Python prerequisites require explicit consent, matching hashes and exact listed directory contents. Dismiss hides only the selected generation without deleting it. Recovery/native-widget/autosave suite:67passed, including approved-plugin execution and all-registry failure rollback. External Python side effects remain outside rollback.

**Next:** EV2-036.

## EV2-036

**Status: complete.** 2 December 2026.

Added conservative age/count retention (five valid generations/thirty days), per-document OS locks and atomic detach before deletion. Latest valid current always survives, including old/untitled work; corrupt/foreign/symlink/staging entries are preserved with diagnostics outside normal bounds. Successful manual save dismisses current generation and prunes older ones; failed/canceled save does not clean recovery. Recovery origin links prevent a later save dismissing a newer source generation. Relevant retention/autosave/restore/native-widget suite:74passed. Unknown/interrupted leftovers require inspection; no project source files are swept.

**Next:** EV2-037.

## EV2-037

**Status: complete.** 2 December 2026.

Reliability gate passed: complete authenticated isolated-X11 suite1965passed, zero skips,92.66s; standalone and suite native runners passed all18workflowchecks. Actualkeyboard/pointer/WMinput covers Brain decision changes plusUndo/Redo, three statefulStep/Stop cycles withRNG/storeorder, failedCtrl+S and subprocess-interrupted recovery Keep/Dismiss/Restore acrossallwindows. Inspected catalog/restoredscreens; source/version/commands preserved in reliability-verification.json. Firstattempt focus andsecondattempt test-timer failures were fixed andrerun, notskipped. Compactstatus/catalogcolumns noted for workspace UI followup; physicalmonitors/otherOS/powerloss/network guarantees remainNOTRUN.

**Next:** EV2-038.

## EV2-038

**Status: complete.** 2 December 2026.

Added startup/File Welcome choices, built-in moving-agent example, new standalone world and guarded project opening with recent-project preferences. Missing/moved recents offer Locate/Remove without touching authored data; failed project preparation preserves the current document. Welcome actions share existing Save/Discard/Cancel and modal gates. Seventy welcome/native-widget/project tests passed, including actual candidate adoption, runnable/restorable example, modal-button routing and preference-only removal. Blank startup alone shows welcome; explicit targets/recovered work remain active.

**Next:** EV2-039.

## EV2-039

**Status: complete.** 2 December 2026.

Added validated native world creation with dimension controls, exact nonnegative integer seed, Empty/Moving agents templates and live cell/agent summary. No allocation or registration changes occur while drafting. New scene retains its project; Welcome Create world creates standalone data. Cancel preserves current scene/history/selection/drafts; accepted dimensions/seed/template drive one detached adoption. Wizard/welcome/native-widget suite62passed. Recovery review also found/fixed directory sorting that changed competing plugin policy registration order; new actual-decision two-directory regression and16restoration tests pass.

**Next:** EV2-040.

## EV2-040

**Status: complete.** 2 December 2026.

Portable scene envelopes omit redundant plugin file paths while preserving engine runtime metadata. Five dedicated move/reload/legacy-path tests pass; 84 existing scene/project/plugin/recovery tests pass. Original source directories were removed in the move tests, and poisoned legacy file metadata was never executed.

**Next:** EV2-041.

## EV2-041

**Status: complete.** 2 December 2026.

Scene/Open-project/Save-As use toolkit selectors with file filters and an explicit File > Enter a path fallback (including home expansion). Detached scene/project preparation preserves Preview, history, schemas, four registries and pending drafts on invalid inputs. 32 dedicated selector/preparation regressions pass; 67 existing lifecycle/Qt/welcome/portability tests and 68 project/plugin/controller tests pass. Save-before-Open refreshes candidates whose scene or shared project inputs were just saved, preserving applied drafts and first main-scene updates while resetting runtime caches and activating current plugin source. In that overlapping save/reopen flow Python setup can execute during validation and again after save; external Python effects remain outside rollback.

**Next:** EV2-042.

## EV2-042

**Status: complete.** 2 December 2026.

Shared compact identity distinguishes unsaved, standalone and project scenes; titles carry dirty markers, full paths are available in tooltips/details, and UTC last-successful manual-save receipts survive canceled/failed saves and autosave. Save As outside a project detaches only after a successful commit. Long names no longer force the main window wider than 1000 px; recovery columns elide with full source/document details available. Fourteen dedicated identity tests pass; 92 existing save/Qt/lifecycle/retention tests pass. Two follow-up Save+New regressions also verify that just-saved project schemas survive creation and the next save, with wizard choices collected only once.

**Next:** EV2-043.

## EV2-043

**Status: complete.** 2 December 2026.

Added a read-only project index and reusable modeless File > Project browser. Scenes, prefabs, schemas and plugins are grouped by type; NPZ sidecars/private plugin files are excluded. Listing never imports sources, and escaping/broken links show diagnostics. Scene entries delegate to the shared replacement flow: Cancel/failed validation preserves drafts and Preview; Save applies drafts to the original scene before opening the chosen one. Refresh keeps selection and history, selected missing files retain useful diagnostics, and project changes update the browser. Fourteen dedicated browser checks pass as part of 103 workspace/identity/Qt/welcome regressions. Full batch verification follows; EV2-044 remains unstarted.

**Next:** EV2-044.

## EV2-034–043 batch verification

**Status: complete.** 2 December 2026. All ten steps were implemented and checked
in sequence. The full engine/DPG/Qt suite passed **2,059 tests, zero failures,
zero skips, in 112.70 seconds**, including all **18 real X11 workflow checks**.
The final native run independently rechecked Brain decisions/history, repeated
stateful Stop/RNG/order, failed saving and interrupted recovery adoption after
the workspace changes. The dated EV2-037 milestone keeps its original evidence.

Five actual X11 captures (main status, project browser, recovery details, Welcome
and New world) were visually inspected. The main window remained 1000×760;
its minimum size hint was 178×256. Full source paths remain in tooltips/details
rather than forcing oversized status geometry. Fourteen README checks passed
after documentation updates; compilation, no-graphics headless imports and
`git diff --check` also passed. The [batch record](workspace-verification.json)
contains commands, versions, source/image hashes and explicit limits.

Save-before-Open regression review found stale pre-save data, stale executable
code and retained caches in an intermediate reuse approach. The final flow
reprepares overlapping scene/project inputs after Save, preserving new data and
normal fresh-world/code/cache semantics. Project-bound New also refreshes
just-saved schemas using the already accepted wizard choices; two regressions
prove the next save cannot delete those definitions. Python setup can run again
in these overlapping flows; arbitrary external Python effects remain outside
rollback. No intermediate approach is retained.

Physical multi-monitor/mixed-DPI and non-X11 platforms remain NOT RUN. EV2-048
will exercise the new picker/create/save/move/open paths with physical input;
this batch does not claim that later gate. Existing user changes were retained.

**Roadmap: 43/100 complete; 57 remaining. Next: EV2-044 — searchable editor action catalog.**

## EV2-044

**Status: complete.** 2 December 2026.

Added headless action descriptions/search and explicit availability reasons, shared QAction instances across native menus/history/toolbar, and Ctrl+Shift+P search from any role including text fields. Invocation revalidates mode/modal/selection/history gates. Search dismisses before invoking the guarded document workflow. Text input retains local Undo/Delete semantics. 44 action/model/Qt checks and 74 file/welcome/Qt regressions pass.

**Next:** EV2-045.

## EV2-045

**Status: complete.** 2 December 2026.

All four editing windows now contain constrained, noncollapsible vertical splitters and View visibility controls. Hiding a section preserves its draft widget/binding, removes hidden input focus and cannot hide the final section. Independent native-window ownership and viewport input remain intact. Ten dedicated layout cases and 56 combined action/layout/Qt/model regressions pass.

**Next:** EV2-046.

## EV2-046

**Status: complete.** 2 December 2026.

Window geometry, section splitter states and section visibility now persist as preferences. Build/Inspect/Code window sets can be selected from every Window menu or action search; Reset workspace restores reachable default geometry and sections. Presets preserve scene/history and keep any omitted draft-owning window visible rather than bypassing close decisions. Twelve dedicated roundtrip/preset/corruption/missing-monitor cases and 68 combined regressions pass.

**Next:** EV2-047.

## EV2-047

**Status: complete.** 2 December 2026.

Every native role now shows explicit Edit/Preview/Paused preview and authoring enabled/disabled status. Restore Edit state is named beside the run controls with a readable explanation of discarded simulated changes and elapsed preview ticks. Titles, permanent mode banners and toolbar help share a headless mode description. Two deep mode/keyboard/RNG/history workflows and 70 combined regressions pass. Existing real-X11 reliability runner independently passed all18checks after the action/layout changes.

**Next:** EV2-048.

## EV2-048

**Status: complete.** 2 December 2026.

Workspace milestone passed: final full suite2097tests, zero failures/skips in150.41s, including18native reliability checks and8newactual-picker workflow groups. Actual Qt folder/file dialogs and world wizard create/save a world inside a project, move/reopen it with original path absent, execute/reload moved source, verify allfivewindow identities/modes, and preserve rawdrafts/history/world on replacement/pickerCancel. Project folder creation, directory rename and Python edits are explicit headless fixtures; no nonexistent GUI project-folder creation is claimed. Actual testing exposed/fixed catalog actions remaining disabled after modalSave and the subsequent refresh erasing failedOpen feedback. A late-open editor now immediately receives shared identity/mode. Current dated source/image evidence: workspace-phase-verification.json. Physical multi-monitor/mixedDPI/nonX11 platforms remain NOT RUN.

**Next:** EV2-049.

## EV2-049

**Status: complete.** 2 December 2026.

Added tool-specific viewport controls for selection, active paint layer/value/radius/shape/mode and prefab choice. Brush values use the existing command dtype/vector/terrain preparation rules before preferences change. Refresh preserves pending tool text; tool/layer/prefab changes finish existing freehand gestures consistently. Prefab selection validates without allocation until a viewport click. Twelve dedicated tests and87combined action/layout/mode/context/Qt checks pass.

**Next:** EV2-050.

## EV2-050

**Status: complete.** 2 December 2026.

Added immutable headless brush footprints with exact brush_cells geometry, exclusive bounds and layer/dtype/value/count feedback. The native viewport draws a detached translucent footprint, clears it on leave/focus/resize and recomputes under camera transforms. Hover never executes commands or consumes RNG. Fixed-height feedback prevents hover text from resizing the viewport during gestures. Thirty-nine headless and eight UI preview cases pass within98combined context/preview/Qt/tool tests.

**Next:** EV2-051.

## EV2-051

**Status: complete.** 2 December 2026.

Added detached real-numeric cell sampling with full-width integer precision, independent vector data, layer/dtype/coordinate feedback and known/unknown terrain identity. The native Sample cell tool and viewport I shortcut copy a value into the Set brush without painting or allocating entities; feedback survives mouse release. Invalid coordinates/layers/types/nonfinite values preserve the previous brush and show diagnostics. New native tools retain compatible serialized Session.tool=paint and reset on document replacement. Thirty headless sampling cases and nine UI cases pass;105combined GUI/model regressions pass.

**Next:** EV2-052.

## EV2-052

**Status: complete.** 2 December 2026.

Implemented inclusive floored/clipped rectangle preview and detached PaintCells sparse command; strict coordinates and deduplication apply Add once. Release commits one exact undo/redo; Escape, focus, hide, resize, tool, modal and Play cancel without writes. Fixed feedback layout sizing and settled queued Qt layout in gesture harness. Headless rectangle 31 cases (115 focused headless checks) and 16 rectangle widget cases passed; combined rectangle/context/preview/eyedropper/desktop integration 112 passed.

**Next:** EV2-053.

## EV2-053

**Status: complete.** 2 December 2026.

Added direction-independent clipped interpolated line previews with half-cell maximum dab spacing, exact endpoint footprints and no fixed dab cap. Convex distance checks avoid revisiting every wide-brush overlap. One PaintCells operation applies Add once per cell; normal release uses its endpoint; cancellation preserves data/history. Line 29 headless and 17 widget cases passed; combined authoring checks 192 passed in 7.63s. Supplemental real X11 probe passed seven gesture groups with exact undo/redo, RNG/store-order checks, focus/resize/Escape cancellation and captures; result out/editor-v2/authoring-probe053-attempt1/result.json. EV2-063 broader gate remains later work.

**Next:** EV2-054.

## EV2-044–053 batch verification

**Complete.** 2 December 2026. All ten requested steps were implemented and
checked sequentially; EV2-054 was not started.

The final combined suite passed **2,292 tests, zero failures and zero skips,
in 149.57s**, on an isolated authenticated X11 display. It includes eighteen
native reliability groups, eight workspace/picker/moved-project groups and seven
supplemental painting groups. The painting probe physically exercises brush
hover and sampling, rectangle/line preview and release, exact one-entry Undo/Redo,
Escape preserving redo, focus loss and actual window resize cancellation. Fresh
rectangle/line/brush captures and source hashes are in
[the batch record](authoring-batch-verification.json). Captures were visually
inspected at 1000×760; the virtual display was 1800×1000 at DPR 1.

The first full run found the new public PaintCells missing from the existing
all-command failure audit, asynchronous auxiliary-window activation delaying
focus cancellation, and an X11 hover test reading before queued pointer/layout
events settled. Added the command failure case (now all 28 exported concrete
commands), made opening a desktop editor settle its current gesture immediately,
and stabilized test focus/layout/input delivery. All 79 affected X11 checks then
passed, followed by the clean full run above. Earlier rectangle tests also
caught queued layout changes during startup; feedback sizing is constant and
the harness settles initial layout before mapping screen coordinates.

The final line set includes an additional tiny finite-segment regression (30
headless line cases), and brush preview includes the zoom/pan check (nine native
widget cases). The line/rectangle/command audit combination passed 98 checks;
the action and shape widget combination passed 75. Compile checks, the documented
headless authoring example, local documentation links and imports that reject
Qt/DPG/pygame passed. Original user changes and earlier dated gate snapshots were
preserved. No legacy files were restored and no commit was made.

Physical dual-monitor/mixed-DPI, Wayland, Windows and macOS remain NOT RUN. The
broader EV2-063 region/box/group/prefab authoring gate remains later work.

**Roadmap: 53/100 complete; 47 remaining. Next: EV2-054 — rectangular region fill.**

## EV2-054

**Status: complete.** 2 December 2026.

Added a separate region-selection tool (G), persistent clipped cell selection and visible Fill selected region/Clear controls. Region release changes only the selection; Fill delegates to existing FillLayerRegion and creates one exact undoable operation. Active layer/document changes clear stale bounds; Edit/Preview and numeric/vector validation gates apply. Fifteen region widget checks passed, including exact scalar/vector set/add/erase undo/redo, failed-fill redo preservation and cancellation; 57 prior shape/context/action regressions also passed.

**Next:** EV2-055.

## EV2-055

**Status: complete.** 2 December 2026.

Added M/Box select with a detached screen-space marquee and release-endpoint picking through the existing rectangle model. Shift unions full live entity IDs, empty boxes clear only without Shift, and entity-center visibility uses half-open viewport edges. Selection works in Edit/Preview/Paused without history/world/RNG writes; focus/modal/resize/tool/document changes cancel. Twenty box widget cases passed alongside region and existing viewport checks (85 combined passed in 3.61s after final fixture corrections).

**Next:** EV2-056.

## EV2-056

**Status: complete.** 2 December 2026.

Native Select now previews single/group translation and commits one TranslateEntities operation on normal release. All selected IDs, Position values and gesture bases preflight before writes; shared bounded delta preserves group offsets. Exact sparse updates retain component/store identities and restore spatial membership on failure; cancel writes nothing. Group command and 18 widget cases passed; combined group/desktop/all-command-audit suite116passed5.40s. Further exact numeric-type and late-Undo-failure regressions passed in the final 83-case focused check (27 group,18 widget,38 audit). Invalidated gesture targets show diagnostics without partial edits.

**Next:** EV2-057.

## EV2-057

**Status: complete.** 2 December 2026.

Added explicit Snap to cell centers preference beside selection/placement, with an unsnapped default persisted in QSettings rather than scenes. Native group ghosts and release use the same shared snapped delta; the primary reaches a feasible center while fractional group offsets remain unchanged. Groups with no feasible center get a readable disable-snapping error. Placement rejects negative/outside coordinates before snapping and allocates only on accepted clicks. Thirty-three pure snapping and12widget cases passed;75combined snap/group/context tests passed4.67s.

**Next:** EV2-058.

## EV2-058

**Status: complete.** 2 December 2026.

Entities Create and shared Edit action now open a guided Marker/Organism/Advanced dialog with optional name, world coordinates and registered component fields. Forms reflect metadata without calling constructors or factories; explicit overrides and required fields validate before Create. Factories run only on confirmation, captured values redo without rerunning, and guided creation preserves simulation RNG on success/failure. Invalid drafts stay open without allocation. Fourteen dialog cases and headless creation checks passed; combined helper/dialog/desktop/action suite84passed6.74s. Presets create data; world modules supply behavior.

**Next:** EV2-059.

## EV2-059

**Status: complete.** 2 December 2026.

Added immutable metadata-only prefab ghosts and native hover feedback. Verified 89 prefab preview/snapping model and widget checks passed in 4.18s; hover changes no live RNG, factories, allocator, image data or history, and click coordinates match the ghost.

**Next:** EV2-060.

## EV2-060

**Status: complete.** 3 December 2026.

Added native count (1–100) and signed/fractional spacing, anchor-only snapping, detached batch ghosts and one-command placement. SpawnPrefabBatch preflights all members/names and captures distinct templates before allocation; preserves RNG and restores allocator/stores/spatial state on late failures. Verified 89 combined model, widget, preview and all-command audit checks passed in 4.12s; additional headless compatibility checks passed 109 in 1.01s, including fresh-slot callback rollback.

**Next:** EV2-061.

## EV2-061

**Status: complete.** 3 December 2026.

Added detached seeded Noise bands and Feature blobs candidates and an Edit-only native Generate terrain dialog. Explicit Preview shows dimensions/seed and owned terrain-color images; any control change invalidates the immutable candidate. Equal settings reproduce bytes without live layers/RNG/entities/caches/history changes. Verified 72 combined preview/dialog/action checks passed in 3.33s; 112 headless worldgen compatibility checks and direct modal launch/no-layer smoke check also passed.

**Next:** EV2-062.

## EV2-062

**Status: complete.** 3 December 2026.

Added exported ApplyGeneratedTerrain and explicit native Apply with world/document/dimension/definition freshness checks. It applies captured bytes once, preserves existing layer/array identity and metadata plus entities/unrelated layers/RNG/queues, reversibly creates absent terrain, and invalidates property/path caches. Unsupported/read-only layers and numeric-limit/stale failures retain history and redo; redo never regenerates. Verified 137 combined Apply/preview/dialog/all-command audit tests passed in 3.71s (31 concrete commands covered).

**Next:** EV2-063.

## EV2-063

**Status: complete.** 3 December 2026.

Completed the direct-authoring acceptance gate with 17 real xdotool/X11 workflow groups, exact world/array/allocator/RNG/store/history Undo/Redo, region Escape retention, group focus/resize/outside-release cases, creator cancellation, prefab batches and both seeded terrain recipes. The standalone wrapper passed in 38.43s; the final full suite passed 2,640 tests, zero skips, in 200.77s, including 50 native Qt workflow groups overall. Review fixed inferred Entity-reference validation before batch allocation (92 focused passes) and included commands_authoring in the public export inventory (42 focused passes). Six native captures were inspected and retained. Single-screen X11/DPR1 was verified; physical dual-monitor, mixed-DPI and other desktop platforms remain NOT RUN. Earlier verification snapshots were preserved.

**Next:** EV2-064.

## EV2-064

**Status: complete.** 3 December 2026.

Organized Entities with explicit instance identity/full IDs, Position/Appearance/Brain/Energy/Mover first, component sections, presentation-only field search and Open type in Components. Forms retain surviving rows and focus/caret/drafts; corrected a parentless Apply button that could briefly become a top-level focus target during refresh. Verified 49 organized-inspector and existing desktop Qt checks passed.

**Next:** EV2-065.

## EV2-065

**Status: complete.** 3 December 2026.

Constraints and inline errors now accompany instance fields. Invalid numeric, choice, text/container and JSON drafts retain their exact input while the valid component value and history remain unchanged. Successful correction clears errors and false conflict state. Verification: 80 focused Qt tests passed (31 validation cases, 14 organization cases and 35 desktop regressions).

**Next:** EV2-066.

## EV2-066

**Status: complete.** 3 December 2026.

Field and component Reset actions restore detached registered defaults through validated, cache-aware commands. Required fields without defaults, runtime and readonly values are explained and excluded; pending drafts are protected. Parent reset follows hierarchy validation. Verification: 13 headless reset tests and 12 Qt integration tests passed, with 80 prior inspector/desktop cases also passing; mutable defaults, constructor/factory neutrality and exact undo/redo were checked.

**Next:** EV2-067.

## EV2-067

**Status: complete.** 3 December 2026.

Multi-selection now describes every selected full ID, shared component fields, equal values versus explicit mixed values, and excluded component presence counts. The primary single-entity form is removed from multi-selection; its pending drafts remain attached to their original targets. Search is presentation-only and workspace panels remain usable. Verification: 80 focused model/widget/reset/layout cases passed (21 selection-model and 8 selection-Qt cases); a typed dictionary-key comparison regression was also checked.

**Next:** EV2-068.

## EV2-068

**Status: complete.** 3 December 2026.

Edit all opens a detached common-field dialog bound to the full ordered selection. MultiSetFields preflights every target, value, class/instance binding, reference and supported setter, with targeted rollback including a partially failing child, store order, spatial mappings, RNG and Brain policy state. One undo/redo restores independent per-entity values; existing field drafts are protected. Verification: 80 focused tests passed, including 14 headless atomic-command cases, 23 Qt multi-edit cases and public API/failure-audit checks. The audit now covers 32 concrete exported commands.

**Next:** EV2-069.

## EV2-069

**Status: complete.** 3 December 2026.

Copy/Paste component data now uses a strict versioned JSON envelope and a detached review dialog. Editable serialized fields transfer through shared coercion and MultiSetFields; runtime/readonly caches are excluded. References clear by default; explicit preservation requires live integer IDs in the same UUID-and-epoch document, preventing cross-document numeric-ID collisions. Pending/stale targets and invalid payloads reject without partial edits. Verification: 60 codec/Qt/controller checks passed, including 26 codec and 30 Qt clipboard cases; malformed envelopes, full-width IDs, Parent cycles, exact undo and actual Brain caches were exercised.

**Next:** EV2-070.

## EV2-070

**Status: complete.** 3 December 2026.

Entity-reference fields now show names with exact full IDs, searchable live-target pickers, view-only Frame, Clear and visible missing/invalid-reference repair. Parent edits retain cycle rejection and clearing removes Parent safely. No reference uses a bounded numeric widget or floating-point conversion. Fixed reference-specific False/0.0 equality so repair to integer zero is undoable without changing ordinary numeric no-op behavior. Verification: 24 Qt reference cases passed, plus 19 initial headless cases and SetFields/command-audit regressions; live IDs above 2**64, stale generations, framing neutrality and exact invalid-type undo were checked.

**Next:** EV2-071.

## EV2-071

**Status: complete.** 3 December 2026.

Versioned policy-parameter descriptions now cover exact built-in constructor parameters/defaults separately from component data schemas. Validation checks required/unknown parameters, finite values, strict booleans/integers, nullable automatic walk step, current scalar boolean/numeric layers and registered callable names. Custom or replaced built-ins use a marked finite-JSON fallback without construction. Rule envelopes/alias precedence remain intact and grammar validation executes no decisions/delegates. Verification: 110 schema/engine/rule/cache checks passed, including 77 new parameter-schema cases and independent constructor/default/registry-identity review.

**Next:** EV2-072.

## EV2-072

**Status: complete.** 3 December 2026.

Configure Brain now offers typed built-in parameters, dynamic layer/function selectors, strict boolean/numeric inputs and the distinct automatic walk step. Advanced JSON remains explicit for custom policies and unsupported current data; valid toggling preserves edits. Apply commits kind and parameters together with stale target/policy/draft checks. Unchanged forms retain omitted defaults and existing policy caches. Verification: 42 focused cases passed (36 Qt and 6 actual-behavior contracts), exercising consumption/movement/navigation, callable decisions, warmed retry/delegate state, undo/redo and repeated Step/Stop restoration.

**Next:** EV2-073.

## EV2-073

**Status: complete.** 3 December 2026.

The structured Rule conditions dialog edits supported operands, six comparison operators and ordered AND clauses with readable summaries. Existing actions, aliases, rule order, envelopes and unrelated metadata remain intact; untouched conditions retain their exact raw representation. Unsupported expressions remain visible in a read-only Advanced view. Child acceptance changes only the parent Brain draft; outer Apply performs one cache-aware command. Verification: helper/widget/parser/action/behavior checks passed, including 23 new headless and 28 Qt condition-editor cases; no browsing RNG/decisions, cancellation and actual Step/Stop/Undo/Redo were checked. EV2-074 actions/presets and EV2-077 phase acceptance remain future work.

**Next:** EV2-074.

## EV2-064–073 batch verification

**Status: complete.** 3 December 2026.

Completed and verified each of the ten steps before advancing. The final combined
suite passed **3,056 tests, zero skips, in 269.77s**, with **57 native Qt workflow groups**, including seven new physical-input groups.
The prior eighteen reliability, eight workspace, seven painting and seventeen
authoring groups were rerun alongside the new seven inspector groups.

The initial all-xcb process ended unexpectedly at test 2,734 without a final summary;
no passing result is claimed for that attempt. It exposed two obsolete
test-fixture assumptions: the legacy DPG picker used a slot-index label, and an
older Qt native click hit a button after taller field hints clipped its input.
Fixtures now use full-ID labels and physically resize/reveal the intended input,
with an explicit focus assertion. Their behavior/cache/recovery assertions
remain intact, and both focused native rechecks passed.

Two additional prefab-batch widget failures appeared in the initial process,
without a traceback before the process ended. The isolated ten-case prefab-batch
module passed offscreen. The final full suite separates in-process widget tests
using QT_QPA_PLATFORM=offscreen from the explicit native runners, which select
xcb on authenticated X11.

Final review also found that desktop shutdown retained owned Qt window trees.
Cleanup now releases those owned windows; the new shutdown regression and
related focused checks passed (61 tests), and an additional eighteen-group
native desktop recheck passed. The interim offscreen final2 process was
intentionally stopped around halfway, without a summary, after this source
change so a single authoritative run could restart against the fix. No passing
result is claimed for that superseded attempt. The result above belongs to the
post-cleanup final3 run of the complete 3,056-test collection.

Eleven native captures were opened and inspected; retained PNG hashes, current
source/document hashes, exact commands and platform limits are in
[inspector-batch-verification.json](inspector-batch-verification.json). The
previous dated verification files and PDF snapshot were preserved.

Roadmap audit: 73/100 complete, 27 remaining. EV2-074 actions/presets and the
EV2-077 phase acceptance gate are not part of this batch.

**Next:** EV2-074.

## EV2-074

**Status: complete.** 3 December 2026 (Asia/Kolkata).

Added detached action/delegation forms for the existing RuleBrain grammar, ordered rule/request editing and explicit Idle, Move right and available scalar-field seeking examples. Typed requests validate registered built-in identities, finite values, layer choices and full-width live references without constructing delegates or invoking handlers. Unsupported existing requests remain read-only and may be retained/reordered without losing raw data. Accepting the child changes only the Brain draft; the existing outer Apply provides one cache-aware scene command.

Verification: 54 headless action-form/parser/engine cases passed; 89 Qt action/condition/Brain cases passed, including 25 new action-form cases. Actual Step/Stop/Undo/Redo, cancellation, raw no-ops, ordering, custom fallback and the entity picker were exercised. Native phase acceptance follows at EV2-077.

**Next:** EV2-075.

## EV2-075

**Status: complete.** 3 December 2026 (Asia/Kolkata).

Added exhaustive detached user-type migration plans covering field additions/removals/conversions, defaults, every live instance and explicit/implicit scene-prefab values. Components now shows a read-only preview; the first Apply prepares review and a subsequent Apply requires the same definition/usages. Global draft resolution cannot bypass review. Deletion shows affected usages and revalidates after confirmation. Persisted project prefab usages are separately inventoried and rejected before mutation because scene Undo does not journal those files.

Commands preserve old/new info/class/instance identities and ordered registry/schema/store/prefab mappings across repeated Undo/Redo. Stale reviews, malformed data, nonzero reference defaults and unsafe references reject before publication. Verification: 145 headless migration/schema/model/project/session cases passed, 67 Qt migration/desktop/file cases passed, and the existing physical five-window probe passed all 18 workflow groups (one wrapper test, 36.66s). Existing fixtures now physically review before type Apply and retain their original behavioral assertions.

**Next:** EV2-076.

## EV2-076

**Status: complete.** 3 December 2026 (Asia/Kolkata).

Added shared fresh source descriptions for Python/package definitions, generated user schemas and project/external plugins. Entities, Components and Systems now resolve the same owner/path/plugin information; plugin classes remain discoverable after their temporary Python module is removed. Source viewers are read-only and can open the owning plugin's Systems diagnostics without executing inspected code.

Pending instance/system fields retain text and expose identity conflicts after replacement or reload, including fields removed from the visible form. A shared conflict indicator opens a retained-text review with explicit Keep/Discard choices. Schema drafts proactively disable Apply/Preview after class/document replacement; changed usages request a new preview while preserving the draft. Failed reload preserves live classes, world, history and otherwise-valid pending text. Verification: 63 combined source/Qt/schema/plugin cases passed in 9.22s, including 11 headless source cases and seven new Qt source/conflict cases. Native cross-window acceptance follows at EV2-077.

**Next:** EV2-077.

## EV2-077

**Status: complete.** 4 December 2026 (Asia/Kolkata).

Closed the Entities/Components phase with a fresh full-suite run: **3,161 passed, zero failures/skips, in 400.92s**. The authenticated X11 run includes 74 workflow assertion groups across six probes; the new phase probe runs 17 groups (seven earlier inspector flows plus ten additional flows), produces 27 hashed captures, and uses actual xdotool input. Five fresh captures were visually reviewed and retained. See [the dated phase record](inspector-phase-verification.json) for commands, reports, hashes and platform limits.

The gate covers ordinary typed fields, Parent cycles, reference repair, action/delegation/preset drafts, reviewed type migration/deletion with explicit and implicit scene prefab usage, exact identity/order/cache Undo/Redo, persisted project-template rejection, source ownership and failed/successful reload conflict retention. Persisted prefab files remain outside scene migration/Undo and reject migration before mutation. Physical dual monitors, mixed DPI, Wayland, Windows and macOS remain NOT RUN.

Regression fixes retain strict validation: the demo factory constructs replacement schemas before attaching old project templates; the DPG scenario now checks nonzero entity-default rejection before applying a valid default. Native fixtures physically reveal clipped controls before clicking. Optional GUI/native tooling can skip the native test in a default headless install; a skipped run cannot establish this phase gate. This provisioned run had no skips.

**Next:** EV2-078.

## EV2-078

**Status: complete.** 4 December 2026 (Asia/Kolkata).

Added [the system-authoring contract](system-authoring-contract.md), reviewed against scheduler, registration, scene, reload, project and desktop lifecycle interfaces. It defines existing-stage/positive-integer frequency edits; unchanged registration ties; next-pass eligibility; per-property source-baseline conflicts; versioned scene overrides; exact loaded project-plugin edit authority; detached buffer/disk/applied identities; syntax-only compile; explicit atomic file Save and later code activation.

Package/built-in and external source remains inspectable read-only. Creating editable project code requires an explicit custom file/template workflow, not rewriting installed code. The shared workflow contract now identifies the intentional source-buffer retention exception to scene draft resolution. EV2-079–083 remain implementation work at this point; templates/complete activation/phase acceptance remain EV2-084–087.

Verification: read-only scheduler/loader/desktop contract review and relative-link inspection; no runtime behavior changed in this documentation step.

**Next:** EV2-079.

## EV2-079

**Status: complete.** 4 December 2026 (Asia/Kolkata).

Added exported `SetSystemStage` / `SetSystemEvery` commands and Edit-only session facades. They validate before mutation, change the existing SystemDef in place, invalidate scheduler cache and preserve callable/module/seq/mapping order. Equal values preserve history/Redo; merged edits retain the first Undo and last Redo values. Frequency edits require a positive Python int, excluding bool/float/NumPy ints. Legacy engine frequencies <=1 retain their previous execution semantics and can be restored by Undo.

SystemDef now tracks independent source stage/order/every baselines. World.add_system captures the effective registration after explicit overrides, without mutating decorator definitions or other worlds. Fingerprints include every; snapshots detach/restore stage/order/every with original code/definition references and invalidate cached order. Updated the 34-command coverage audit.

Verification: **177 passed in 2.47s** across schedule commands, systems, command failure/no-op audit, world commands, state/snapshots/session/API, plugin migration and describe tests. Adjacent serialization/plugin-save/spatial/run coverage: **81 passed in 3.19s**. New 33-case schedule suite observes actual execution, ties/frequency/module gates, repeated exact identity/state/RNG Undo/Redo, invalid/no-op preservation, registration overrides and Step/Stop schedule rewind. Diff checks passed.

**Next:** EV2-080.

## EV2-080

**Status: complete.** 4 December 2026 (Asia/Kolkata).

Added engine-only `simworld.system_overrides` helpers to collect, prepare and apply portable overrides. Scene envelope version remains 1. New `editor.system_schedule` version 1 records only changed stage/order/every properties, their source defaults and module/function identity. `editor.system_order` remains a matching compatibility view; legacy-only scenes still load. Conflicting dual views reject. The full batch validates names, ownership, stages, values and defaults before any assignment; stale/unknown data reports the system/property.

Plugin reload reconciles overrides within its registration rollback boundary and before component migration. Unedited properties adopt new source defaults; an edited property's changed default/owner, or removal of an overridden system, rejects the whole reload. Compatible overrides and enabled state survive. Rejected setup/override reconciliation restores the scheduler stage list in place, registrations and sequence counters. Arbitrary plugin in-place mutations of unrelated existing world data and external side effects retain the previously documented rollback limits.

Verification: **151 passed in 4.08s** across new persistence/reload tests, scenes, plugin reload/data/save, recovery restore, save transactions, schedule commands and systems. Adjacent project/document preparation/recovery/serialization/snapshot/command-audit suites: **134 passed in 6.51s**. The 39 new cases include complete-batch rejection, malformed/versioned/legacy metadata, portable project moves, recovery, Step/Stop, legacy source frequencies and source/default/missing-system conflicts. Diff checks passed.

**Next:** EV2-081.

## EV2-081

**Status: complete.** 4 December 2026 (Asia/Kolkata).

Systems now offers existing-stage choices and a full-width integer frequency form beside enabled/order/module controls. Apply uses the new validated session commands and scene persistence; invalid input stays editable without state/history changes. Pickers update when source adds an existing stage, while retaining pending text and reload identity conflicts.

The tree displays execution rank separately from the actual registration sequence. A pure `system_preview.system_execution` helper and selected-system notice explain the next pass at the current tick, with system-disabled → module-disabled → frequency-skipped → eligible precedence. Preview uses committed values, treats tick zero as due, preserves legacy intervals and draws no RNG/calls no system. Eligibility is not guaranteed execution if an earlier system interrupts or changes gates.

Verification: **101 passed in 9.31s** across new schedule widget/preview tests, desktop/source-conflict tests and versioned persistence. After updating live choices for a newly added stage, the new schedule suite passed **31 tests in 2.14s**. Cases compare every preview to actual scheduler execution, retain invalid drafts, use Apply/Undo/Redo/save/reopen/Step/Stop, and observe module/system gates. Read-only review found no runtime blocker; its execution-rank label correction was applied. Native end-to-end system authoring remains EV2-087.

**Next:** EV2-082.

## EV2-082

**Status: complete.** 4 December 2026 (Asia/Kolkata).

Systems can open a separate basic Python text window for a selected loaded project plugin. `source_drafts.owned_plugin_path` checks authority without creating buffers: a regular direct .py file in the original project's real plugins directory, excluding package/external/nested/symlink paths. `SourceDraftStore` retains buffers by document ID/project root/canonical path. Typing changes detached text only; local text Undo remains separate from scene history. Window close/Escape hides and retains. Scene replacement keeps old buffers read-only for copy/discard; it never retargets their files. External-editor access rechecks authority.

Every desktop window offers retained Python-buffer access and a separate unsaved count. Scene Save/Apply/Play do not resolve or save these buffers. Polling uses the existing timer. Content SHA-256 detects changes even with equal file size/mtime; statuses show buffer, disk and applied source identities. `ModuleState.applied_source_digest` is runtime-only, outside serialized options. The loader hashes exactly the compiled UTF-8 bytes, and reload publishes only after setup, override reconciliation and component migration succeed; failure retains the old applied identity.

Quit separately offers Keep open/Discard/Cancel at this step, with discard deferred until scene decisions/save succeed. Syntax checking and file Save remain EV2-083.

Verification: 30 headless draft cases; **80 passed in 1.58s** after loader publication staging review, including constructor-observation failure/success tests. Combined draft/widget/conflict/schedule/shutdown coverage: **83 passed** (15 new Qt cases). Root integration run: **109 passed in 11.92s** across desktop/file workflows, source drafts, session plugins and schedule forms. Checks cover history merge boundaries, local Undo/CtrlS isolation, selection/hide/close, same-mtime changes, external access, actual document replacement, Scene Save/Step, Preview read-only and deferred Quit discard after Cancel/failed save. Read-only lifecycle review and diff checks passed.

**Next:** EV2-083.

## EV2-083

**Status: complete.** 4 December 2026 (Asia/Kolkata).

Added explicit syntax-only compilation and file Save to retained project Python buffers. Check syntax and local Ctrl+S never execute source. Save validates UTF-8/syntax and fresh ownership, preserves file mode, writes/flushes/fsyncs a same-directory temporary and atomically replaces only the selected file. It adds/seals no scene-history command, reloads no code and marks no scene edits clean. Unchanged saves preserve exact original bytes/CRLF/inode/mtime. Newer buffer text arriving during a successful Save stays pending against the saved snapshot.

External-file conflicts review one captured disk text/hash. Cancel changes nothing; Use reviewed disk explicitly adopts that exact version; Overwrite reviewed file requires the exact displayed digest again immediately before replacement. Missing files are not silently recreated. Ownership/document/mode changes, syntax errors and write/replace failures retain editable text and the previous file; temporary cleanup uses the original parent directory descriptor where supported, including directory-rename races. These are bounded pre-replacement checks, not cross-process compare-and-swap or a multi-file source transaction.

Quit separately offers Save source files, Discard buffers, Keep open and Cancel. Source saves are individual explicit writes: an earlier success remains if a later member fails. Discard is deferred until scene decisions/save succeed. Failed syntax/Save, newer text during Save and unreviewed/changed pending buffers keep Quit open. Hiding/closing an individual buffer still retains it. Saved, disk and applied identities stay separate; activation remains an explicit Reload, with the integrated workflow planned in EV2-085.

Verification: **60 headless source-draft cases**, **179 focused headless/loader/persistence cases passed in 2.97s**, and **130 combined Qt/headless cases passed in 12.14s**, including **31 source Qt cases**. These exercise nonexecution, exact-review conflicts, CRLF/no-op behavior, cleanup failures/races, retained newer edits, unchanged running code, independent scene history and Quit/partial-file-save behavior. Read-only implementation and documentation reviews found no remaining material blocker. Two inspected layout captures show schedule controls and saved-but-unapplied Python; these are offscreen Qt layout evidence, not EV2-087 native acceptance.

Final combined command: `/tmp/simworld-native-tools/run-native-x11 env QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests --override-ini=addopts= -q --tb=short --basetemp=out/editor-v2/batch083-final` — **3,362 passed, zero failures/skips, in 410.01s**. Six fresh authenticated X11 probes passed **74 assertion groups**; this includes seven repeated earlier inspector flows. The [batch verification record](systems-batch-verification.json) retains current source hashes, reports, capture hashes and exact limits. Physical dual-monitor, mixed-DPI, Wayland, Windows and macOS remain NOT RUN; the system-authoring native gate remains EV2-087.

Updated the README, developer/API documentation and current roadmap boundaries. The complete batch is EV2-074–083; **83 of 100 steps complete, 17 remain**. EV2-084 custom-system templates, EV2-085 integrated activation, EV2-086 observed execution and EV2-087 native authoring acceptance remain unstarted.

**Next:** EV2-084.

## EV2-084

**Status: complete.** 4 December 2026 (Asia/Kolkata).

Added a reviewed custom-system template workflow in Systems. A detached, frozen proposal captures document/world/project/directory identity, unique public Python identifier, existing stage and valid public API source. Cancel creates nothing. Explicit Create publishes one complete project/plugins/*.py file through a flushed/fsynced temporary and exclusive no-overwrite link, with fresh ownership/collision checks and anchored cleanup. No plugin code executes or registers, no scene command is added/sealed and scene dirty/clean state is untouched.

Create opens a retained editable Python buffer using a private publication receipt bound to the actual created file. Forged/copied/unpublished plans cannot grant access; changed initial content/inode rejects before first opening. Subsequent Save retains the original buffer binding and normal external-file review. Once explicitly loaded from the same file, authority and applied identity transition to the live plugin. External-editor access now shares the same fresh created/live path guard. Package, symlink, nested and external source stays read-only.

Verification: **54 new headless template cases**, **210 focused/adjacent cases passed in 3.11s**; **149 Qt/source/schedule/conflict cases passed in 14.41s**, including **20 new template Qt cases**. Checks cover actual typing/Create/Cancel/Escape/close, stale document/project/mode/transaction/ownership, portable names, collisions/races, write/flush/fsync/link failures, unchanged history/world/RNG and Save-before-activation. Read-only review found no remaining material blocker; diff checks passed. Explicit activation integration follows in EV2-085.

**Next:** EV2-085.

## EV2-085

**Status: complete.** 5 December 2026 (Asia/Kolkata).

Added reviewed activation of one selected plugin, including first activation of a new owned project file. Systems lists loaded plugins and available project plugin files; source buffers offer Reload. A frozen activation plan captures the document/world/project/directories, live registration/schedule identities and exact saved bytes/hash. Preparation and the review execute no Python. Explicit Reload validates the original binding and displayed saved digest, then the loader consumes those exact bytes rather than rereading a possibly changed file. Existing loaded external plugins remain explicitly reloadable without becoming writable.

Pending buffers offer Save and Reload, Reload reviewed saved disk while retaining text, or Cancel. Save and Reload verifies that buffer text did not change, the original live/project binding still matches and saved bytes equal the reviewed text; another externally adopted version requires fresh activation review. Scene drafts are retained and invalidated visibly when their targets are replaced. Syntax/setup/ownership/review failure retains editable text and the previous applied identity.

First activation reuses the registration rollback boundary: systems/events/actions/layers/modules, component/policy/function/module registries, stage order, sequence counters and plugin directories. Success records only the selected prerequisite directory; it never executes neighboring plugin files. Applied identity publishes after successful setup, override reconciliation and supported component migration. Arbitrary in-place mutations of unrelated world data and external Python effects remain outside rollback. Component replacement or removed systems clears incompatible scene history with a diagnostic; compatible same-name code-only reload retains history. Source Save remains outside scene history.

Verification: **34 new headless activation cases**, fresh root run **276 passed in 5.86s** across activation, loader/reload/isolation, source buffers/templates, overrides and portable scenes; **32 new Qt activation cases** plus the source/template integration run **83 passed in 30.04s**. Separate adjacent Qt run passed 299 cases; old reload fixtures now choose the explicit review. The existing full **17-group native inspector probe passed** after physically driving its new review controls. Tests include selected-file activation without neighbors, exact reviewed execution through late disk changes, rollback, all binding drifts, syntax/write/runtime failures, retained pending/field drafts, history boundaries, fresh-project activation → relative scene Save/reopen → observed frequency. Read-only review found no remaining material blocker; diff checks passed.

**Next:** EV2-086.

## EV2-086

**Status: complete.** 5 December 2026 (Asia/Kolkata).

Systems now separates the next-pass eligibility prediction from actual observed execution. Scheduler stores one immutable last-pass record with a monotonically increasing attempt ID, captured pass tick, actual decision ticks, stage slots and ran/skipped/failed/not-reached results. It observes the real enabled/module/frequency branches and distinguishes system, system-command, event and stage-command failures. Snapshot order, gate calls, commands, dispatch, clock semantics and RNG consumption are preserved. Weak definition/function identity checks prevent a replaced implementation or reused object ID from receiving earlier execution credit without retaining removed code.

A pure system_observations.system_observation helper reads records without executing, sorting or warming scheduler caches. The compact Qt panel shows version-bound outcomes, optional last measured duration and existing cumulative profiler totals by name. Profile/Reset are runtime diagnostics outside scene history and dirty state. Labels explain timing scope, failed attempts, overhead, name-based accumulation across implementations and retention after Stop/Restore. Long summaries are bounded with complete recorded detail in tooltip/accessibility text; pending scene fields/focus are not rebuilt.

Verification: **21 new headless cases**; **126 focused scheduler/run/events/state/benchmark tests passed in 1.35s**. **10 new Qt cases**; **86 adjacent observation/schedule/system tests passed in 3.20s**. Covered actual traces, live gate/tick changes, all failure phases, exact profiling clock reads, safe primitive exception diagnostics without user str/repr/metaclass/equality hooks, immutable bounded/garbage-collectable records, stale/replaced/unweakrefable identities, pure queries, Preview diagnostics and retained Stop state. Read-only review found no remaining material blocker; compile/diff checks passed. Native end-to-end authoring acceptance follows in EV2-087.

**Next:** EV2-087.

## EV2-087

**Status: complete.** 5 December 2026 (Asia/Kolkata).

Passed the system-authoring native acceptance gate. A new isolated static project drives all claimed editor actions through xdotool on authenticated X11: template Cancel/name conflict/Create, retained source typing, syntax failure and valid Save without execution, hide/reopen/local Ctrl+S, external-file Cancel/Use reviewed disk/Overwrite and stale-digest rejection, first activation and stale review, stage/frequency Apply with cross-window exact Undo/Redo, actual frequency/module/system gates, Profile/Reset and exact Stop, failed setup/override activation, pending Save and Reload versus saved-disk activation, class migration/history boundaries with retained conflicts, and scene Save/reopen executing saved code while the old buffer remains read-only. Fixture construction and external actor writes are labeled separately.

The new probe passed **14 groups with 21 verified PNG hashes**; its standalone wrapper passed in **53.53s**. An initial combined run passed 3,533 tests but exposed an older workspace fixture that did not confirm the new Reload review. That fixture now physically selects the reviewed saved version; its focused rerun passed in **13.25s**. Fresh complete gate: **3,534 passed, zero failures/skips, in 483.06s**. Seven fresh native probes passed **88 assertion groups**, including seven repeated earlier inspector assertions. No application runtime change was needed for the older fixture correction.

The [phase verification record](system-authoring-phase-verification.json) retains exact commands/log hashes, the failed-attempt explanation, source hashes, fresh native reports and captures. Reviewed native images show saved-but-unapplied source, schedule/eligibility controls, retained unsaved text after disk activation and reopened execution. Scope remains one authenticated virtual X11 screen at 1800×1000/DPR1; physical dual monitors, mixed DPI, Wayland, Windows and macOS are NOT RUN. The runtime-failure native flow covers plugin setup/activation; scheduled-function failure paths have focused scheduler coverage. Phase F is complete; scale/accessibility work begins at EV2-088.

**Next:** EV2-088.

## EV2-088

**Status: complete.** 5 December 2026 (Asia/Kolkata).

Recorded the pre-hierarchy desktop interaction baseline with a reproducible benchmark tool and 17 focused new cases (29 adjacent cases passed in 0.70s). A three-configuration native smoke passed before the retained run. The complete retained baseline passed 27 fresh serial worker processes in 540.53s: 1k/3k/10k populations × Simulation-only, Entities-only and all-five windows × 3 repeats, 3 warmups and 10 retained samples each. Every pooled timing has 30 raw samples with median, nearest-rank p95 and min/max; import/fixture/desktop construction are separate.

Reports retain actual visible/constructed handles, hidden refresh work, exact full-ID input targets, current 400-row presentation cap, actual query counts, CPU/OS/RAM/affinity/versions/DPI, xdotool/helper provenance, per-stage current/peak RSS and exact source/archive hashes. Native latency includes process startup/IPC/dispatch/paint, separately from synchronous/API/QtTest callback metrics. The measured runtime is archived before EV2-089. Source drift fails the batch; credentials, settings, recovery and unrelated files are excluded.

All workers preserved world fingerprint, store order, RNG, history token, dirty state and tick 0. One shared session/controller and inactive simulation timer were verified; measured advance calls were zero and one explicit Edit timeout called advance exactly once without a tick. At 10k, all-five refresh+pending paints measured median/p95 **344.32/414.94ms**, and native Entities search including IPC **564.08/678.59ms**. Whole-worker after-sample RSS ranged 120.7–202.4 MiB, including retained correctness oracles/instrumentation; this is not per-window allocation or realtime capacity.

See the [protocol/results](interaction-baseline.md) and [verification record](interaction-baseline-verification.json), including the retained source archive. Native scope is one virtual X11 screen at 1800×1000/96 DPI/DPR 1; physical multi-monitor/mixed DPI, Wayland and other operating systems remain NOT RUN. No editor runtime code changed in this step. Read-only review and retained artifact/hash checks passed.

**Next:** EV2-089.

## EV2-089

**Status: complete.** 5 December 2026 (Asia/Kolkata).

Added a complete immutable, GUI-independent hierarchy model with stable slot-order traversal, deterministic cycle-cut parents, full generational IDs and explicit total/match/context/filtered/visible/collapsed counts. Name or exact-ID filtering combines with AND component requirements; unmatched ancestors remain context without implicitly matching descendants. Unknown types create no stores. Reverse ancestor propagation handles deep paths linearly. Active filters temporarily reveal matching paths without changing caller collapse IDs.

Entities now provides branch-column Expand/Collapse, Expand all/Collapse all, component/name filters and counts over the full model. Branch clicks and outside releases do not change selection. Passive rebuilds block selection signals and retain hidden selections/primary, focused field text/caret/local Undo and pending drafts. Ctrl/Shift selection retains hidden live IDs. Document replacement resets collapse state; stale-generation/item callbacks cannot target a reused slot. Visual indentation is bounded while tooltips retain actual depth. Legacy Dear PyGui hierarchy behavior is unchanged.

Verification: 23 new pure cases; **91 focused hierarchy/commands/GUI-model/API cases passed in 2.62s**. **80 adjacent Qt/desktop/selection/workspace cases passed in 15.86s**; the final branch-release guard reran all **12 new Qt cases, passing in 2.65s**. Tests cover 10k depth, full models beyond 400 rows, cycles, IDs above 2**53, unknown/AND filters, temporary expansion, read neutrality and retained drafts/selection. Pure and UI read-only reviews found no material blocker. Bounded row materialization is the next step, EV2-090.

**Next:** EV2-090.

## EV2-090

**Status: complete.** 5 December 2026 (Asia/Kolkata).

Added an immutable row-window helper over the complete filtered/collapsed hierarchy, with clamped integer starts, positive limits, exact source row identities/full IDs and short tail ranges. The Qt tree now materializes at most 400 rows. Earlier/Later, one-based First row and a labeled model-range scrollbar reach the entire result, with explicit range counts; normal tree scrolling stays inside that range. Reveal primary scrolls within the current range or opens one containing the same full ID without changing selection or clearing filters/collapse.

Range rebuilds preserve hidden selections and their primary, pending field objects/text/caret/local Undo, and stable full-ID anchors where possible. Ctrl/Shift selection retains off-range IDs. Per-item actions validate document, widget ownership and live generation; an old document's range request rejects. Filters position near the first direct match. A header-stretch issue caught by a real row-click test was corrected so the Branch action cannot absorb ordinary row selection.

Verification: **24 new pure window cases; 59 focused helper/model/hierarchy cases passed in 1.22s**. **112 combined Qt/window/hierarchy/desktop/selection/workspace cases passed in 18.53s**, including seven new range cases and twelve retained hierarchy cases. Checks cover 10,000 entities and last-ID reachability, rows beyond the old cap, tail/empty ranges, query/context counts, off-range additive selection, retained focus/drafts, stale item/document callbacks, and delete/reparent Undo restoring supported world/order/RNG/history. Compile/diff checks passed. Explicit range navigation is documented; this step does not claim seamless full-model virtualization or a performance improvement without comparison to EV2-088.

**Next:** EV2-091.

## EV2-091

**Status: complete.** 5 December 2026 (UTC).

Defined one keyboard policy for core windows, detached dialogs and instance fields. ValueRow Enter/keypad Enter validates and commits once, retains invalid text, and Escape discards only the focused pending field. Native text Undo/Delete and multiline source Enter/local Ctrl+S stay local. Delete/Duplicate require viewport or entity-hierarchy focus; shared scene/file/search actions still pass through the single dispatcher and modal/availability guards. Modified viewport keys cannot fall through into plain tools.

Added explicit focus paths, core accessible names/label buddies and full-model hierarchy arrows/Home/End/Page navigation across bounded ranges. Branch navigation retains document/full-ID/generation checks. Custom dialogs suppress incidental first-button defaults, including dynamically added buttons, while preserving deliberately marked Entity Creator Create and source-review Cancel defaults. Focused button Enter runs once; table delegates commit cells without also accepting the dialog. Qt's own file/input/message dialogs retain native behavior.

Verification: **185 combined keyboard/hierarchy/desktop/source/multi-field Qt cases passed in 66.02s**. After the final dynamic-button and creator-table regressions, **all 40 keyboard cases passed in 12.34s**. Checks include keyboard Create, scene Save/Open/New Cancel, local source typing/Undo/Save, field validation/cancellation, text and modal shortcut guards, row-range seams and retained focus/drafts/world/store/RNG/history. Read-only runtime and prior range reviews found no material blocker; diff checks passed. The developer guide records the key/focus matrix. Native assistive-input and platform-boundary evidence follows in EV2-093.

**Next:** EV2-092.

## EV2-092

**Status: complete.** 5 December 2026 (UTC).

Added shared Display preferences in every native Edit menu and action search: Light/High contrast and whole-number 8–22 point fonts. The dialog stages choices and explicitly applies them, persisting only two appearance QSettings keys. Invalid saved values fall back safely; actual active/inactive/disabled, placeholder, selection and inline-feedback palette contrasts are checked. Textual diagnostics and standard disabled states remain visible. Scene commands/saves, plugin source, history, world/order/RNG/time and the single simulation clock are unaffected.

The QApplication appearance service uses copied original font/palette/stylesheet and ordered live leases. Latest creation/Apply owns global presentation; closing another owner leaves it alone, closing the owner restores the latest live preferences, and closing the last restores exact originals. Existing widgets and text documents remain intact, including pending fields, source text, focus, caret/selection and local Undo.

Native content now scrolls around its retained panel/splitter tree at large fonts or small windows; source actions use two columns, field labels wrap, source ownership text loses its fixed pixel cap, and tool feedback reserves two font-relative lines. Review caught a focused field falling outside the outer scroll area after growing 8→22 pt. A coalesced, QObject-bound reveal after actual range/layout updates now keeps the same focused descendant visible without refocusing/rebinding; stale focus, hidden areas and shutdown are guarded.

Verification: **19 new appearance-service/dialog cases and 10 new layout cases**. Earlier adjacent run **149 passed in 45.38s**; final combined appearance/layout/keyboard/workspace/tools/schedule run **124 passed in 33.83s**, including the new focus-visibility regression. Read-only reproduction confirms both nested viewports retain the focused field after 8→22 pt, with no further material issue. Compile/diff checks passed. These are logical-font and offscreen layout checks; actual available native scaling/accessibility exposure is next, with physical mixed-DPI support not inferred from them.

A subsequent read-only failure-path review reproduced an appearance lease surviving a DesktopApp constructor exception. Initialization now cleans its own partial subscriptions/timer/windows and releases the lease before re-raising the original error. Two early/late constructor regressions passed; the final appearance-service file passed **21 cases in 2.02s**, restoring exact prior presentation and live lease identities while preserving the prior editor. The existing **14-group native system-authoring probe passed again** through its wrapper in **50.85s** against the scrollable layouts. No extra simulation clock is added; focus visibility uses deferred presentation callbacks with QObject lifetimes.

Visual inspection of the first EV2-093 capture exposed Qt stylesheet font caching: locally styled bold/error labels retained the old point size. Appearance now refreshes existing style caches after actual global font/palette/stylesheet changes, including restoration, without assigning explicit per-widget fonts or resetting text. Relayout also exposed an idle viewport resize calling pointer_up and sealing an unrelated history merge group; resize now finishes only active gesture/stroke/pointer/capture state. Final **23 appearance cases passed in 4.44s**, including real header/hint/error/source controls at 8→22→8 and cached theme colors. The final **148 adjacent appearance/layout/source/shutdown/viewport gesture cases passed in 36.21s**, preserving exact history state and active resize cancellation. Fresh native captures are regenerated against this correction.



**Next:** EV2-093.

## EV2-093

**Status: complete.** 5 December 2026 (UTC).

Added two isolated actual-X11 probes at DPR 1 and emulated uniform DPR 1.5. The same virtual 1800×1000 screen has logical geometry 1800×1000 and 1200×667 respectively. Real xdotool move/resize and pointer locations verify logical-to-physical coordinates. An actual external offscreen move is followed by explicitly labeled API placement recovery. Native input switches independent windows, opens/cancels a tool choice, types an instance draft and cancels only that draft with Escape.

Queries record Qt accessible names/descriptions/roles/values/states/actions/key bindings, and an external gdbus/busctl client genuinely reaches the application, editor, Position.x field and action interfaces over a disposable private AT-SPI bus (72 queried nodes in each retained case). No accessible action or screen reader is driven. A separate labeled API phase applies High contrast/22 pt and observes retained focus, actual input/label/styled-error/bold-heading font sizes, focused centers inside both scroll viewports and screenshots. Field/widget caches are corrected under EV2-092, rather than treating their old-font capture as acceptance.

The wrapper overrides an offscreen parent with native xcb, removes inherited bus addresses and uses a dedicated process group with TERM/KILL cleanup. A synthetic timeout test verifies descendant termination; non-POSIX paths skip explicitly. Reports retain source/helper/image hashes, native geometry/targets, toolkit and external-bus observations, and exact world/store/RNG/history/dirty/selection/time invariants. One shared controller and one inactive simulation timer remain; advances and ticks are zero.

Final focused command used an authenticated private X11 helper, an intentionally offscreen test parent and a poisoned inherited AT-SPI address: **3 tests passed in 15.53s** (two native scale cases plus process cleanup). Both cases passed **7 assertion groups**, with **8 verified PNGs total**; current source guards and all invariants passed. Earlier probe-only corrections handled Qt's Button/PushButton enum alias and bounded the accessibility traversal to the relevant editor branch. No runtime code was added by this probe. The first combined run passed 3,692 cases and failed one older native workspace fixture. Its click helper did not scroll to the now-clipped Systems Reload button. The helper now scrolls existing bars using actual X11 wheel input and checks the widget under the pointer before clicking. All eight workspace workflows passed on recheck (**1 test in 14.03s**). The application runtime was unchanged. Fresh combined gate completed on **7 December 2026 (Asia/Calcutta)**: **3,693 tests passed, zero failures/skips, in 607.66s**. Nine fresh native probe reports passed **102 assertion groups**, including the seven accessibility groups repeated at DPR 1/emulated DPR 1.5 and seven earlier inspector assertions repeated by a broader probe. All 331 frozen code/config hashes match before/after the suite. The [batch verification record](authoring-scale-batch-verification.json) preserves the earlier failure and focused correction, fresh logs/reports, hashes, reviewed images and limitations. This verifies EV2-084–093 as a batch; seven release steps remain and EV2-094 is next.

**NOT RUN:** physical dual monitors, physical mixed-DPI/per-monitor transitions, Orca or other screen-reader acceptance, Wayland, Windows and macOS. Actual object exposure, contrast and emulated uniform scaling do not certify accessibility or those unavailable configurations. The next seven steps are the release/lifetime/optimization/migration/install/handoff audits; EV2-094 is next.

**Next:** EV2-094.

## EV2-094

**Status: complete.** 7 December 2026 (Asia/Calcutta).

Added 30 repeated close/reopen/raise/minimize/restore cycles over four auxiliary windows, eight project replacements with a retained stale input, Cancel checks, artificial disconnected-display recovery and four shutdowns immediately after queued font relayout. The audit found and fixed a strong reference in the queued focus-reveal callback; weak references now allow final disposal.

**Verification:** 49 passed, zero failures/skips, 42.92 s. One timer/advance owner, unchanged listener/action sets, stale-binding rejection and weak-reference/top-level-widget disposal checks passed. [Evidence](lifetime-verification.json). This is deterministic Qt API stress; physical display disconnection is NOT RUN.

**Next:** EV2-095.

## EV2-095

**Status: complete.** 7 December 2026 (Asia/Calcutta).

Recorded a justified **no application performance change** after nine fresh native workers (all five windows; 1k/3k/10k entities; 21 samples per metric/population). Refresh-plus-paint median/p95 was 71.15/81.99, 128.81/157.03 and 348.60/362.70 ms. Native search reached 1182.54/1283.89 ms at 10k; no realtime capacity or speedup is claimed. Full-model cache invalidation and input debounce require separate contracts.

All workers preserved fingerprint/order/RNG/history/dirty/tick; all 18 supported canvas/tree image pairs were exactly equal. Raw timing noise, RSS, worker/source/image hashes and a frozen source archive are retained in the [decision and protocol](performance-decision.md) and [verification](performance-decision-verification.json). Benchmark tool checks also passed; see the linked log for the exact count.

**Next:** EV2-096.

## EV2-096

**Status: complete.** 7 December 2026 (Asia/Calcutta).

Audited supported legacy world/scene/project inputs, recovery, reviewed schema migration, schedule overrides, exact-byte source activation, source saving and plugin/save failure boundaries. Six new integration cases exercise all five open windows: supported replacements reject retained instance/type/activation/file drafts, and unsupported old/future versions preserve the current document.

**Verification:** 354 passed, zero failures/skips, 53.98 s. Includes injected save checkpoints and killed-writer recovery; supported fingerprint/order/RNG comparisons; visible read-only old source text; and existing stale review/reload rollback checks. [Audit matrix, sources and exact log](failure-boundary-verification.json). Scene-v0 requires an explicit migration; arbitrary trusted-Python side effects and cross-process source-write races remain outside the documented transaction guarantees.

**Next:** EV2-097.

## EV2-097

**Status: complete.** 7 December 2026 (Asia/Calcutta).

Reran the delivered workflows with actual X11 pointer/keyboard input and unmodified native file dialogs. Entity/type/system/world edits, migration review/conflicts, source Save/Reload, scene/project files, interrupted recovery, viewport tools and shared Preview/Restore passed.

**Verification:** 10 pytest checks passed, zero failures/skips, 302.22 s; nine fresh native reports contain 102 assertion groups (including repeated inspector flows and two scale variants, not 102 unique features). Six new screenshots were visually inspected and retained, with source/image hashes in the [native release evidence](release-native-verification.json). Large fonts require scrolling and can truncate compact status/header text. One virtual X11 screen and emulated uniform DPR 1.5 do not establish physical multi-monitor, screen-reader, Wayland, Windows or macOS acceptance; those paths remain NOT RUN.

**Next:** EV2-098.

## EV2-098

**Status: complete.** 7 December 2026 (Asia/Calcutta).

Published the [desktop user guide](../../docs/desktop-guide.md), updated the deep developer guide and reconciled README/design/workflow status. Covers all five windows, type versus instance editing, shared history, source buffer/disk/applied versions, Save/Reload, Preview/Restore, stale drafts, failure outcomes and recovery exclusions. Deferred tools and unverified display/platform paths are explicit; the PDF remains labeled as its earlier dated snapshot.

**Verification:** three complete model examples ran independently in subprocesses/temp directories; 19 focused documentation/API checks passed in 0.99 s; 454 local Markdown links resolved; desktop launcher help and whitespace checks passed. [Publication sources and example evidence](guide-verification.json).

**Next:** EV2-099.

## EV2-099

**Status: complete.** 7 December 2026 (Asia/Calcutta).

Fresh isolated **non-editable wheel installs** passed for core-only, Qt desktop and retained Dear PyGui environments. All 97 package Python sources matched the checkout; pip checks, optional-import boundaries, launcher help/missing-Qt guidance, exact command/scene/Restore comparisons and bounded native launch/disposal passed. Fresh Qt smoke used cached 6.12.0; the main native suite used 6.12.1. [Installation evidence](installation-verification.json) retains actual versions, wheel/log hashes and the corrected deleted-timer harness attempt.

**Final regression:** 3,702 passed, zero failures/skips, 624.51 s. Nine freshly rerun native reports contain 102 assertion groups, including repeats. A separate actual-xcb lifetime run passed four checks in 12.60 s. All 333 frozen code/config hashes were unchanged. [Regression command, complete reports, source guard and limits](release-regression-verification.json).

**Next:** EV2-100.

## EV2-100

**Status: complete.** 7 December 2026 (Asia/Calcutta).

Published the [local release handoff](release-handoff.md) with delivered scope, the fresh 3,702-test regression result, native workflow/lifetime evidence, isolated wheel installations, measured interaction costs, exact image/state comparisons, known limits and NOT RUN configurations. Reconciled current README/developer/window/workflow status without rewriting historical gate counts. All 100 roadmap steps now have sequential progress entries and checked plan items; no next implementation step remains.

**Verification:** all 333 tested code/configuration hashes still match; the 336-file code/guide archive was checked against its internal checksums; all seven current gate records passed; the three executed guide programs remain byte-identical; current local documentation links resolve and whitespace checks pass. The [final handoff verification](release-handoff-verification.json) records the exact ledger, source/archive/document/evidence hashes and final link count. Physical mixed/dual monitors, screen-reader interaction, Wayland, Windows/macOS and other interpreter/platform matrices remain explicitly NOT RUN, with deferred tools listed separately from completed scope.

**Next:** none — local release handoff recorded.
