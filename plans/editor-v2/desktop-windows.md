# Native desktop editor windows

**EV2-001–100 complete.** The [local release handoff](release-handoff.md) links
the final regression/install evidence and explicitly unverified configurations.
Use the [desktop user guide](../../docs/desktop-guide.md) for current controls.
The [fresh native release workflows](release-native-verification.json),
[lifetime audit](lifetime-verification.json) and
[failure-boundary audit](failure-boundary-verification.json) supplement the
earlier dated gates. The [performance decision](performance-decision.md) records
the measured stress limit and justified no-change outcome.
The [progress log](progress.md) and [native gate](native-verification.json) record
the first usable frontend and its untested monitor/platform configurations.
The [inspector phase gate](inspector-phase-verification.json) preserves the
completed EV2-077 acceptance evidence; the
[systems batch record](systems-batch-verification.json) records EV2-074–083.
The [EV2-087 system-authoring gate](system-authoring-phase-verification.json)
passed; available display/platform limits remain explicit.
The [earlier batch record](authoring-scale-batch-verification.json) adds the
hierarchy, keyboard, appearance and bounded accessibility checks: 3,693 passing
tests and 102 native assertion groups across nine fresh reports. Uniform
DPR 1.5 is emulated; physical monitor and screen-reader limits remain explicit.
This document refines the
[Editor v2 roadmap](README.md) around the requested workflow: keep the simulation
viewport on one monitor and edit entities, components, systems and the world in
independent desktop windows on other monitors.

The delivered frontend has five ordinary desktop windows belonging to one running
editor: **Simulation**, **Entities**, **Components**, **Systems** and **World**.
Each can be moved, resized, minimized and brought forward independently. Moving a
window to another monitor must not create another simulation or another project.

## Frontend decision and prototype

The implemented frontend uses **PySide6 with Qt Widgets**.
Qt documents `QMainWindow` as a top-level widget, and its close-event API allows
the application to refuse a close before the window disappears. These are useful
building blocks for the window and unsaved-work behavior; the dated native gates
record this application's integration checks.
[Qt QMainWindow](https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QMainWindow.html),
[Qt QCloseEvent](https://doc.qt.io/qtforpython-6/PySide6/QtGui/QCloseEvent.html).

The existing Dear PyGui frontend has one OS viewport containing editor panels.
Dear PyGui explicitly distinguishes the OS viewport from its internal windows.
Making those panels float inside that viewport would not meet this request.
[Dear PyGui viewport documentation](https://dearpygui.readthedocs.io/en/latest/documentation/viewport.html).

The foundation gate established five native windows sharing one selection and
command history, renderer presentation and cancelable dirty close. Its records
include display scaling, keyboard focus, image-coordinate conversion and
placement evidence. Physical dual-monitor/mixed-DPI and unavailable platforms
remain NOT RUN; later implementation does not extend those platform claims.

The frontend migration retains the engine, world model, headless
editor commands, scene formats and existing tests. It reuses the viewport renderer's
pixel output in a native image widget; map pointer coordinates through the actual
displayed image rectangle and scale. Replacing the renderer or rewriting the
simulation is outside this design.

## One application behind all windows

Use one application controller to own:

- One `EditorSession`, current world, project, scene identity and selected entities.
- One command stack and scene dirty state, visible consistently in every window.
- One registry of open editor windows and their detached drafts.
- One action catalog, log/diagnostic stream and save/replacement coordinator.
- One simulation advance timer and one application shutdown path.

The GUI owner thread performs live-world reads, commands, scene replacement and
simulation steps. Each window is a view/controller client, rather than an owner of
another world. Window callbacks delegate to the shared workflow APIs. They must
not mutate stores directly or call `world.step()` independently.

The single timer advances the session from elapsed time. Opening four editors,
repainting the viewport, minimizing a window or refreshing a table must not
multiply simulation speed. View refreshes may run at a lower bounded cadence.
Expensive live-world work remains serialized; later background jobs receive
detached inputs and return results to the owner thread. A worker thread cannot
read or mutate the live world while it is stepping. Separate experiment workers,
if introduced later, do not become alternative owners of the editor session.

Prevent reentrant Apply, save, reload and scene-replacement operations. A callback
that opens a dialog must not allow another window to commit a half-completed
operation through a nested event loop. Disable conflicting actions for the whole
operation and publish notifications after a successful commit or rollback.

Every window title identifies its role and current project/scene. Show scene
dirty state separately from an unapplied form draft or an unsaved source file.
One window manager entry point opens or raises the existing window of each role;
the initial release does not need multiple copies of the same editor window.

## The five windows

### Simulation window

Keep the main window focused on the world image and the run workflow:

- Project/scene identity, scene save state and File/Windows/Help actions.
- Play, Pause, Step, speed and **Restore edit state**, with visible Edit/Preview/
  Paused status. Explain that Restore discards simulated changes.
- Select, paint and spawn tools; zoom, pan, fit and visible tool previews.
- Selection and hover feedback, with actions to reveal an entity in Entities or
  open the relevant World definition.
- Compact errors/status and access to the shared console; additional diagnostics
  can open when needed rather than occupying the viewport permanently.

The viewport continues to operate if the other four windows are hidden. Closing
this main window requests application exit and runs the global unsaved-work
policy. It must not quit before the controller has resolved drafts and saves.

### Entities window: individual objects and their values

The Entities window answers **which objects exist, and what values does this one
have?** Start with a searchable hierarchy/list and a selected-entity detail area.

Provide create, duplicate, rename, parent/unparent and delete actions; show the
full generational entity ID when requested. Selecting here updates the viewport,
and selecting in the viewport reveals the same entity here without losing a
focused draft. Add a Frame selected action.

The detail area lists the component instances attached to that entity. It allows
adding/removing instances and editing supported serialized fields with typed
controls. `Position.x = 10` here changes the selected entity's value. It does not
change the Position type's default for everyone. Explicit links open a component
definition in Components and a policy/source definition in Systems where relevant.

Show multi-selection clearly. Shared-field editing and group commands may be
added incrementally; do not silently apply the primary entity's form to every
selected entity. Batch Apply must validate the complete target set, create one
undo entry and preserve all previous data/history if it fails.

EV2-064–073 now deliver grouped/searchable instance fields, inline validation,
registered-default resets, explicit mixed values/exclusion counts, atomic shared
field edits, reviewed component clipboard data and full-ID reference controls.
Configure Brain offers built-in typed parameters and custom Advanced JSON;
structured conditions preserve existing rule actions/aliases. Child acceptance
changes the Brain draft only; outer Apply commits it. EV2-074–077 add action
forms, delegation/presets, reviewed migration Apply/Delete and visible draft
conflicts after definition replacement. The earlier
[batch evidence](inspector-batch-verification.json) remains dated; the
[phase gate](inspector-phase-verification.json) records the broader completed
physical-input acceptance.

Deleting an entity must not redirect a draft or watch to a new entity that reuses
its slot. Track the full entity ID and the session/world generation. Dead or
replaced targets make the draft stale and require a visible resolution.

### Components window: data types and definitions

The Components window answers **what data can entities hold?** Provide a catalog
of registered component types with category, description, field types/defaults,
limits, serialization status, ownership and usage count. A separate usage view
can reveal entities containing that type in Entities.

Distinguish these actions in names and descriptions:

| Action | What changes |
| --- | --- |
| Edit instance values | Fields on a selected entity, in Entities |
| Add/remove an instance | Whether one or more entities have the component |
| Edit a component definition | A user schema and migration of its affected data |
| Delete a component definition | The schema and affected instances under an explicit deletion policy |

User-created data schemas receive a detached form with name, documentation,
fields, defaults, limits, tooltips and supported choices. Apply shows which live
instances and prefab definitions are affected. Preview added/removed fields and
values that require defaults or conversion. Validate all affected data before
publishing a new class or schema. Schema Apply/Delete is one atomic, undoable
scene edit, with an explicit confirmation for destructive removal.
Current migration scope includes live instances and explicit/implicit scene
prefabs. Affected persisted project-prefab files are rejected before mutation;
the editor does not silently migrate those disk files.

Python-defined built-in/plugin component types remain inspectable but are not
silently rewritten by the data-schema form. Show **Defined in Python** and an
Open source action. Adding a data component does not create a new system or an
executable behavior. The first release retains the existing supported schema
types rather than promising arbitrary Python types through a form.

Because component registration is process-global, keep one active scene/session
and coordinate schema publication through the owner controller. Open forms must
invalidate or refresh their field bindings after schema migration, undo or code
reload. No window may continue using an obsolete class object.

### Systems window: execution and trusted source

The Systems window answers **what runs, in what order, and where is it defined?**
Show systems grouped by scheduler stage and their actual execution order. Each
row exposes name, enabled state, stage, numeric order, module and frequency;
details include documentation, declared reads/writes, source and registration
sequence. Execution rank and registration sequence are distinct. Effective
eligibility previews the **next scheduler pass at the current world tick**:
disabled system, disabled owning module and frequency skip are different states,
checked in that order. Tick zero is due for every positive frequency; tick
increments after the pass. This metadata preview executes no Python or RNG.
Actual observed execution appears separately, with attempt/tick identity,
ran/skipped/failed/not-reached outcomes and optional timing. Last observations
and cumulative timing totals remain after Restore. Reads/writes are descriptive
metadata, not enforced dependencies.

Current editable controls enable/disable a system or installed module and change
numeric order, an existing stage or every-N-ticks frequency. Order is
resolved by **stage, numeric order, then registration sequence**. A within-stage
reorder control must display the resulting order. Crossing a stage boundary must
not look like an ordinary reorder if it changes different execution semantics.

EV2-079–081 deliver validated Edit-only stage/frequency commands, scheduler cache
invalidation, exact Undo/Redo and snapshot restoration. Frequency requires a
positive Python integer; booleans, fractions and nonpositive edits reject.
Legacy source intervals at or below one retain their every-tick engine behavior
until explicitly edited. Versioned editor metadata persists only overridden
stage/order/frequency properties with their expected source owner/defaults.
Loading validates the whole batch; missing systems/stages and incompatible
overridden source baselines reject before partial application. Compatible reload
retains overrides, while properties without an override adopt new source defaults.

The window must distinguish scene scheduling overrides from Python decorator
defaults. Module setup options
remain read-only unless a module has a validated reconfiguration contract;
editing an options dictionary does not necessarily rerun its setup code.

Read-only source inspection remains available for Python-owned definitions.
EV2-082–083 add retained, modeless buffers for an explicitly selected loaded
project plugin whose authoritative file is a regular direct `.py` child of the
current project's `plugins/` directory. Symlinks and external/package files are
not writable through this workflow. Display the bound path, document identity,
buffer baseline, disk and applied SHA-256 values. Selection/window changes retain
text; document replacement retains the original buffer read-only. **Create custom
system** reviews a unique name/stage and public API template, then publishes one
project plugin without overwrite or execution. A private receipt grants a buffer
only for the file actually created by that document.

**Check syntax** compiles without executing Python. **Save source**, including
local Ctrl+S, checks syntax, ownership and content digests, then atomically
replaces one file while preserving its mode. External changes open a review with
Cancel, Use reviewed disk or Overwrite reviewed file; the reviewed digest is
rechecked before resolution. Invalid syntax, missing files, stale review tokens
or write failure retain the buffer and prior file. Source Save changes no world,
scene dirty state or scene Undo history, and never executes the new code.

**Reload plugin** is an explicit Edit-only trusted-code action with diagnostics
and the documented rollback/history rules. Until Reload, Step/Play uses applied
code even when saved disk source differs. Its review offers Save and Reload,
Reload reviewed saved disk while retaining text, or Cancel. Exact reviewed bytes
and live bindings are rechecked; first activation loads only the selected file.
Syntax validity does not certify plugin execution; these are trusted Python
plugins with the current loader's execution authority.

Show when disk source differs from loaded code. A successful reload may replace
component classes and clear incompatible undo history; explain that result and
invalidate affected drafts across all windows. A failed reload keeps the prior
live world/registrations and applied digest inside the loader's rollback boundary
and reports the error; arbitrary Python external effects remain outside rollback.
Saving a source file is a file
operation, and does not pretend to be an undoable scene command.

### World window: space, terrain, layers and global data

The World window answers **what environment do these entities live in?** Group
controls into Overview, Terrain, Layers, Settings and Resources.

Provide typed forms to define/edit terrain, including colors, movement properties
and custom supported properties. Provide layer creation and supported property
editing, with dimensions, dtype and shape clearly shown. Keep overlay visibility
and other view preferences separate from durable simulation data. A form must
not imply that changing displayed dtype/shape can safely convert an existing
array unless that conversion is designed and validated.

Show world dimensions and seed identity. Width/height remain read-only until a
separate resize design handles every layer, out-of-bounds entity and reference.
New-world and generation previews operate on detached candidates and require an
explicit Apply/replacement action. Changing the RNG seed affects subsequent
random choices; regenerating the environment is a distinct operation.

Settings and supported JSON resource values use the existing validated commands.
Reserved runtime resources such as RNG, tick, time and settings internals are
read-only diagnostics. Show unsupported resource types clearly rather than
offering a misleading generic JSON edit. Systems and module execution controls
live in Systems, with links from this window instead of duplicate editors.

## Drafts, shared history and keyboard focus

A draft is detached, unapplied form data. Scene edits enter the shared history
only through an explicit Apply or an established completed gesture. For ordinary
single-field widgets, choose and document one commit boundary such as Enter or
editing completion. Focus changes must not unexpectedly Apply large forms.

Record a draft's target, session/world generation, relevant schema/code identity
and base revision/value. If another window, Undo, scene replacement or reload
changes that base, mark the draft **stale**. Offer Reload current values, discard,
or an explicit reviewed merge where supported. A stale Apply must not silently
overwrite newer state. Keeping a draft across window switches is expected;
retargeting it to a newly selected entity is forbidden.

All windows display the same next Undo/Redo action and scene save status. While
focus is in a text editor, text Undo/Redo and Delete belong to that text control.
They must not also undo scene commands or delete an entity. Scene shortcuts are
routed once by the shared action catalog, in the appropriate focused context.
Modal decisions disable conflicting actions in every editor window; an ordinary
window losing focus is not a scene close or an implicit Apply.

Preview and Paused are read-only for scene authoring in this release. Every
window enforces the same session guard. Starting Preview must resolve pending
scene drafts first; it cannot take a snapshot while a user thinks an unapplied
form is already part of the world. Restore edit state refreshes all windows and
invalidates incompatible drafts under the agreed policy-cache snapshot contract.

## Close, Save and Save All

Closing Entities, Components, Systems or World closes only that editor window.
If it has an unapplied scene draft, offer Apply, Discard or
Cancel using the correct terminology. Cancel leaves the window and its contents
alive. A clean editor window may hide and later reopen without altering the
world, selection or simulation timer. Closing it does not save the scene or quit
the application. Source-buffer windows are a scoped exception: Close/Escape/Hide
retains the detached text and a shared Python-buffers indicator reopens it.

Closing Simulation or choosing Quit invokes one controller workflow across all
windows. List pending scene drafts, dirty scene data and unsaved source buffers
separately. New/Open resolves scene work but retains old-document source buffers
read-only. Pause simulation advancement while resolving
the global decision; Cancel restores the previous run/pause state without losing
the pre-preview edit snapshot. Exit is accepted only after required saves have
succeeded or the user explicitly discards the listed work. Forced process
termination remains a recovery case, not a cancellable close guarantee.

Use these distinct save meanings:

| Action | Contract |
| --- | --- |
| Save scene | Save committed authored scene data. If scene drafts exist, show that they are unapplied and offer review/apply or cancel. |
| Apply | Validate a scene draft and commit one undoable edit; it does not itself write the scene file. |
| Save source | Check syntax and reviewed disk state, then atomically write the selected owned plugin file; do not reload it or mark the scene clean. |
| Save All | Review/Apply accepted scene drafts, then save scene/project members. Python buffers remain separate and unsaved. |
| Reload plugin | Execute the explicitly requested saved trusted plugin through the existing loader; never run automatically because Save All was used. |

Save All validates accepted scene drafts before mutation. Successful scene edits
remain undoable if later scene writing fails; dirty state and failed drafts stay
available for retry. A failure never completes a pending exit or replacement.
Scene Save/Save All and Play never save/apply Python buffers.

Quit separately offers Save source files, Discard buffers, Keep open and Cancel.
Keep open aborts Quit and raises the source windows. Save resolves each file
explicitly; failure/cancellation or remaining unsaved text aborts Quit. Earlier
successful authorized file writes remain if a later save fails. Discards are
deferred until the final exit decision commits, so a later scene Cancel or failed
save retains the buffers.

Saving multiple unrelated paths is not automatically an all-or-nothing filesystem
transaction. Define staging/commit/recovery behavior for the project's owned
scene, schema and layer members, report separate source-file outcomes, and
test failures between writes. Do not claim that every previous file is preserved
after every possible failure unless the implemented transaction proves it.
Recovery captures committed authoring state separately from manual saves. If
unapplied forms and unsaved source buffers are omitted, say so visibly instead of
implying autosave protects them. Those buffers are not recovered by the current
edit-recovery bundle.

## Multiple monitors and desktop behavior

Persist each window's visibility, normal size/position and a best-effort screen
identity as editor preferences. These preferences do not dirty the world. Restore
positions against currently available screen rectangles; disconnected monitors,
changed scaling and invalid preferences must leave every window reachable.
Provide **Windows → Bring all windows to current screen** and **Reset window
positions**, plus one Open/Raise action per editor.

Request reasonable placement and activation from the OS. Actual placement,
stacking, taskbar grouping, focus stealing and monitor identification depend on
the window manager/compositor. The prototype must test these on the available
environment. A successful single-monitor or Xvfb run is not evidence of physical
dual-monitor behavior, mixed-DPI correctness, Wayland placement, Windows or macOS.
Record unavailable combinations as **NOT RUN** with the missing environment.

Moving the viewport between monitors must preserve correct image size, pointer
mapping and selection coordinates. Moving a form must preserve draft text and
focus. Detached windows must not be permanently always-on-top or constrained to
the Simulation window's desktop rectangle. Minimize/restore behavior should be
measured and documented rather than assumed from toolkit defaults.

## Migration and optional dependencies

Prototype the native host in a separate optional frontend module, then port one
window at a time using the existing headless model adapters and command APIs.
Keep toolkit-specific widgets, signals and image conversion outside engine,
serialization and headless editor modules. Core installation and imports must
work without PySide6, Dear PyGui or pygame. A missing optional frontend dependency
gets a clear launch-time installation message.

During transition, choose one frontend per editor process. Do not run Qt and DPG
event loops together or start multiple GUI processes containing copied live
simulations. Keep the current launcher behavior explicit until native workflow
parity and migration checks justify changing its default. Packaging/extra names,
version constraints and the old frontend's retention/deprecation are deliberate
decisions backed by installation and platform evidence.

Establish shared controller/action ownership before porting controls, and grow
save/draft coordination as each window becomes usable. Reuse existing engine
tests; add frontend-independent tests for new draft, scheduling and save
contracts, then real-input tests for native behavior.
No check in the completed original blueprint establishes this new frontend's
correctness automatically.

## Acceptance story and evidence

The following story defines the desktop acceptance scope; observed results and
unavailable configurations are recorded in the [final handoff](release-handoff.md). The initial native
foundation gate covers ported supported controls and shared-window behavior;
the dated reliability and inspector gates cover their completed scopes.
System-authoring steps 084–087 are complete: reviewed templates, exact saved-code
activation, observed execution and their native gate. Full hierarchy browsing,
bounded row ranges, keyboard editing and readable font/theme preferences are
also implemented. Lifetime/failure audits, native release workflows, revised
guides, isolated installs and the complete regression gate have passed; the
[handoff](release-handoff.md) retains platform limits and deferred boundaries.

1. Open one project and all five native windows. Put the viewport on one available
   monitor and Entities/Components/Systems/World on another. Record actual monitor
   and scaling evidence, or mark the unavailable physical setup NOT RUN.
2. Create two entities in Entities. Select one in the viewport, edit its energy
   in Entities and see both windows reflect the same object. Undo from another
   editor window and recover the exact scene state and component-store order.
3. Create a user component in Components, add it to an entity and edit only that
   instance. Preview/apply a schema change affecting existing instances/prefabs,
   then undo it exactly. Built-in definitions remain clearly Python-owned.
4. Change a supported system's order/enable state in Systems. Verify actual
   execution order and module gating, save/reopen, and see the same overrides.
   Include the delivered stage/frequency commands, saved overrides and exact
   Undo/Redo; distinguish pure next-pass eligibility from observed execution.
5. Define terrain/layers through World forms, paint them in Simulation and undo
   one gesture. Invalid definitions preserve the previous world and history.
6. Leave a draft open, change its target from another window, and observe a clear
   conflict rather than a silent overwrite. Type Delete and Ctrl+Z in text fields
   without deleting entities or invoking duplicate scene Undo actions.
7. Play while all windows refresh. Confirm one timer advances the world, every
   authoring control is guarded, Pause freezes it and Restore returns supported
   data, policy state, store order and RNG to the edit snapshot.
8. Save a trusted plugin source draft without executing it; then explicitly
   reload and inspect success/failure diagnostics. External file changes and
   class-replacing reloads must invalidate conflicting drafts predictably.
9. Close/reopen one auxiliary window without quitting the application. Cancel a
   dirty native close of the main window. Exercise failed Save All, retry and
   interruption/recovery with honest coverage of unapplied drafts.
10. Disconnect or simulate removal of a saved monitor, restart and retrieve all
    windows. Repeat supported focus/resize/image-coordinate checks at recorded
    scaling settings and retain app-only screenshots of the tested results.

Acceptance records actual PASS/FAIL/NOT RUN results, commands, toolkit versions,
supported platforms, state/image comparisons and remaining limitations. A model
test can establish command correctness; it cannot establish native window
movement, focus or close behavior. A failed claimed interaction blocks that
milestone. Completed work is bounded by the dated records and EV2-100 status.
All 100 steps are complete within the recorded configuration/scope; unavailable
physical/platform paths remain explicitly NOT RUN.
