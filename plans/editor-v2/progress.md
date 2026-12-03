# Editor v2 implementation progress

This log records work against the [100-step roadmap](README.md). The original
[194-step progress log](../progress.md) remains the completed engine/editor
history. Record actual results here; old verification results are not a new
desktop frontend baseline.

**Current: EV2-001–063 complete (63/100; 37 remaining), 3 December 2026.**
Next: EV2-064 — organize Entities instance editing. The
[authoring phase gate](authoring-phase-verification.json) records 2,640 passing
tests, zero skips and 50 native Qt workflow groups. Earlier entries below retain
their dated results and next-step statements.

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
