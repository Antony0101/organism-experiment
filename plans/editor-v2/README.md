# Editor v2: independent desktop editors

**Status: EV2-001–063 complete (63/100); next is EV2-064, organized Entities instance editing.** See the
[progress log](progress.md) for fresh evidence and display limitations.
The roadmap was revised 1 December 2026 to
incorporate the user's requirement for **independent desktop windows**, including
placement on different monitors. This supersedes the earlier panel-first draft.

The [completed 194-step plan](../README.md) remains the implementation history.
This follow-up roadmap has **100 small, sequential steps, EV2-001–EV2-100, across
seven phases**. EV2-064–100 are unstarted; numbering changed during the initial
proposal revision. Read the [desktop window design](desktop-windows.md) for the
detailed interactions and ownership rules.

The [shared workflow contract](workflow-contract.md) fixes the window, draft,
history, mode and close behavior for the native implementation. The current user
batch is EV2-054–063, implemented and verified separately in sequence.

Launch with `.venv/bin/python -m simworld.editor.desktop`; open the four editors
from **Window**. Installation and controls are in the [project README](../../README.md#independent-desktop-editor-windows).
The foundation [verification snapshot](native-verification.json) records 12 X11 workflow
checks and the full 1,864-test suite with no skips. See the [window captures](../../docs/artifacts/editor-v2-native.png).
Physical dual-monitor/mixed-DPI and Wayland/Windows/macOS remain NOT RUN.

The reliability milestone is complete: [policy cache correctness](policy-cache-contract.md),
[recoverable multi-file saves](save-protocol.md), native close barriers and
[edit recovery](recovery-format.md) include startup discovery, explicit
Restore/Dismiss/Keep and conservative retention. The dated
[reliability gate](reliability-verification.json) reports **1,965 passed, zero
skips**, including **18 native workflow checks**. Workspace steps 038–043 add
Welcome/Recent projects, a validated creation wizard, portable scene plugin
references, toolkit and typed-path pickers, compact shared identity and a project
browser. The dated [038–043 batch record](workspace-verification.json) preserves
those checks. The [workspace phase gate](workspace-phase-verification.json)
passed **2,097 tests, zero skips**, including eight real picker/create/save/move/
open workflow groups alongside eighteen reliability groups. Shared action search,
section splitters, persisted layouts, Build/Inspect/Code presets and explicit
mode explanations are implemented. Authoring steps 049–063 add contextual tools,
brush/prefab ghosts, sampling, rectangle/line/region tools, box selection,
group moves/snapping, guided creation, prefab batches and seeded terrain
preview/Apply. The dated [044–053 record](authoring-batch-verification.json)
retains its painting evidence. The [EV2-063 phase gate](authoring-phase-verification.json)
passed **2,640 tests, zero skips, in 200.77s**, including **50 native Qt groups**
(17 new direct-authoring groups). Six inspected captures and current source
hashes are recorded separately from earlier snapshots. There are 37 steps left.

## The requested experience

Keep a main application window for the simulation viewport, project/file actions
and Play/Pause/Step/Restore. Open four editors as independent desktop windows:

| Desktop window | What the user edits | Essential distinction |
| --- | --- | --- |
| **Entities** | Search/create/duplicate/delete/name/parent entities; add/remove their components and edit instance values; configure existing brains | Changing one entity's Position does not change the Position type |
| **Components** | Browse registered types, defaults and constraints; create/edit user data schemas; preview migrations and affected entities/prefabs | Type definitions differ from instance values; Python-owned types have a source workflow |
| **Systems** | Inspect execution order/module gates; edit enabled/order and, after new commands exist, stage/frequency; draft custom plugin source and explicitly activate it | Saving Python text differs from reloading executable code |
| **World** | Edit supported settings/resources, layers and terrain; preview/apply generation; control viewport painting options | World data differs from viewport preferences; dimensions need an explicit resize design |

All five windows show the same project, world, selection and mode. They share
one history: an edit made in Entities can be undone from Systems. A Window menu
opens, raises and reopens each editor. Closing one editor preserves the document
and the other windows. Window positions/sizes are preferences, with recovery for
missing displays and platform placement restrictions.

Each editor is a genuine top-level desktop window. Internal Dear PyGui windows,
tabs, screenshots or separate application copies do not satisfy this requirement.

## Frontend decision

The [host decision](host-decision.md) selects **PySide6 / Qt Widgets** after the
native prototype and implementation gate. Qt top-level windows and cancelable
close events underpin the implemented native workflow.
[Qt main windows](https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QMainWindow.html),
[Qt close events](https://doc.qt.io/qtforpython-6/PySide6/QtGui/QCloseEvent.html).

The retained DPG app creates one Dear PyGui context and one OS viewport. Dear PyGui
distinguishes that viewport from its internal windows; adding four `dpg.window`
containers alone would not deliver the requested desktop layout.
[Dear PyGui viewport documentation](https://dearpygui.readthedocs.io/en/latest/documentation/viewport.html).

The native frontend reuses the engine, `EditorSession`, validated commands,
history, schemas, scene formats and existing viewport renderer. One GUI owner
thread and one bounded simulation-advance timer serve all windows.
Qt's GUI classes belong on its main
thread. [Qt threading documentation](https://doc.qt.io/qt-6/threads-qobject.html).

Native handles, RGBA presentation, X11 keyboard/pointer input and close/cancel
passed the foundation gate. Monitor/platform limits are recorded separately.
The DPG launcher remains available during transition; core installation remains
NumPy-only, with Qt supplied by the optional `desktop` extra.

## Delivery priorities

1. Establish the five-window desktop foundation and port existing supported editing actions.
2. Fix behavior-cache correctness and make saves, closing and recovery reliable.
3. Make projects and desktop workspaces easy to create, reopen and navigate.
4. Add direct viewport authoring with previews and one undo per gesture.
5. Improve instance/type editing, typed behavior forms and migration feedback.
6. Add deliberate system schedule and Python-source authoring.
7. Verify scale, focus, drafts, multi-monitor behavior and fresh installation.

The first native-window milestone ends at EV2-023. Reliability follows at
EV2-037; guided workspace at EV2-048; direct authoring at EV2-063; improved
Entities/Components at EV2-077; system authoring at EV2-087. These are scope
boundaries, not calendar estimates. Each milestone may ship after its gate with
its remaining limitations stated explicitly.

## Sequential roadmap

| Phase | Steps | Outcome | Acceptance gate |
| --- | --- | --- | --- |
| [A: Native desktop foundation](00-desktop-windows.md) | 001–023 | Main viewport plus four independent editing windows sharing one session | Real native windows, cross-window edits/history, close/reopen and focus |
| [B: Trust and recovery](01-trust.md) | 024–037 | Correct policy edits, recoverable project saves and edit autosaves | Cache/state/save/close/recovery failures exercised |
| [C: Projects and workspace](02-workspace.md) | 038–048 | Guided world creation, pickers, portable projects and desktop presets | Create/open/move a project with consistent identities and drafts |
| [D: Direct world authoring](03-authoring.md) | 049–063 | Brush/placement previews, region tools, box selection and group moves | Real gestures with exact undo and cancel |
| [E: Entities and Components](04-inspector.md) | 064–077 | Friendly instance forms, multi-edit, behavior forms and safe type migrations | Native field/type editing and cross-window history |
| [F: System authoring](05-systems.md) | 078–087 | Durable schedule overrides and explicit plugin source Save/Reload | Observed execution, persistence and failure handling match the UI |
| [G: Scale, accessibility and release](06-verification.md) | 088–100 | Complete hierarchy browsing, usable desktop input and evidenced handoff | Full suite, real input, installation, state/RNG and window-lifetime checks |

Read the relevant code and baseline before each change. Make the smallest
working change, run focused checks and inspect the diff. Keep related user and
developer documentation current as steps land. Create `plans/editor-v2/progress.md`
when EV2-001 starts; record changed files, commands, actual results, limitations
and the next step. Do not prefill PASS evidence or check boxes during planning.

Complete and verify each step before advancing. Stop at its boundary unless the
user requested a batch, and still verify every step separately within that batch.
If a step becomes too large, record smaller reviewable subparts and finish those
sequentially. Phase gates include the full relevant suite and genuine native-input
workflows. Missing infrastructure remains NOT RUN; a failed observed workflow
blocks its milestone. Model tests alone do not prove desktop interaction.

## First complete release story

By the release gate, a user should be able to:

1. Open Entities, Components, Systems and World as independent desktop windows, and move them between available monitors.
2. Create a world, paint terrain in the viewport and undo a whole gesture once.
3. Create an organism and change that instance's component values in Entities.
4. Define a user component in Components, preview affected usages, apply it and undo it from another window.
5. Configure system scheduling, create/edit a project-owned Python system and explicitly Save/Reload it in Systems.
6. Save/reopen the project and observe the same supported definitions, values and schedule.
7. Run or step the single simulation while all authoring windows respect Preview/Paused; Restore returns to the original edit state.
8. Close/reopen individual editors, cancel application exit with unsaved work and recover a supported interrupted edit session.

The native-foundation milestone provides current supported controls. Richer
forms, stage/frequency editing and source authoring belong to their later steps;
their controls must not imply those capabilities exist early.

## Shared contracts

- One controller owns one `EditorSession`, world, ordered selection, history, save identity and preview lifecycle. Views never own competing mutable world copies.
- Scene mutations go through validated headless commands and remain atomic/undoable. Meaningful do/undo/redo checks use both `world_fingerprint` and `store_order`; runtime-policy correctness needs behavioral checks too.
- Views bind to logical identities and session/world epochs. Undo, delete, schema migration, Stop, scene replacement and plugin reload invalidate stale callbacks and conflicting drafts.
- Switching windows preserves drafts. Applying a draft checks its base version. Local close resolves that editor's draft; Save/replacement/Quit resolve all relevant drafts before the document action. Cancel preserves the session.
- Scene Save, Python file Save and code Reload are distinct actions. Source saves need conflict detection and atomic file writes. Reload is explicit, Edit-only and uses documented rollback/history rules; its undo contract must never pretend disk code is scene data.
- Only Edit allows authoring. Preview/Paused are read-only across all windows; one shared bounded timer advances the simulation. Stop/Restore obey the supported snapshot/cache contract.
- Correct Brain cache invalidation makes changed kind/params effective while preserving valid stateful snapshots. Blanket cache resets on every refresh or restoration can destroy runtime state.
- Manual project-save scope includes scene, sidecars, schemas and affected metadata. Use a recoverable commit protocol and interrupt/fault tests; success feedback does not make separate writes atomic.
- Autosave captures supported authored state and commits a complete recovery bundle without overwriting manual saves or altering history/dirty tokens. Unsaved Python drafts and runtime-only objects require explicit coverage/omission rules.
- Python-owned component/system definitions stay distinct from user data schemas and world-local schedule overrides. Data schemas cannot manufacture executable behavior. Type migrations validate entities, prefabs and defaults before applying.
- Width/height are read-only after world creation until resizing has explicit layer/entity migration semantics. Seed changes never silently imply regenerating the world.
- Core/session/commands stay GUI-independent. Native Qt imports belong in optional frontend modules; existing DPG imports retain their frontend boundary. Preserve old scene/project loading through versioned editor metadata where necessary.
- Window geometry, focus and theme are editor preferences. Compositor limits, missing monitors, high-DPI behavior and assistive technology results must be reported from actual tests rather than promised universally.

## Deferred from this focused release

The earlier draft's new chart/trace suite, expanded prefab library, named runtime
checkpoints and repeated experiment runners move to later scope. Existing prefab,
log and profiler capabilities remain available where ported; their expanded
workflows are not silently included in these 100 steps.

Full behavior graphs, live authoring during Preview, continuous rewind,
multi-scene composition, linked prefab inheritance, concurrent editing, 3D and
world resizing are also deferred. Native multi-window hosting is now a core
requirement, so a frontend migration is a planned decision rather than excluded.

## Repository evidence

- [Current implementation and known limits](../../out/final_verification.md).
- [Shared workflows and commands](../../simworld/editor/session.py).
- [Current frontend lifecycle](../../simworld/editor/gui_dpg.py).
- [Existing field/world/schema views](../../simworld/editor/gui_panels.py).
- [Headless presentation models](../../simworld/editor/inspector.py).
- [Viewport/rendering services](../../simworld/editor/viewport.py).
- [Snapshot and runtime-cache behavior](../../simworld/editor/state.py).

The baseline step records existing behavior and tooling; native frontend code
has not yet been implemented. No original completed step is reopened.
