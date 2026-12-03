# Native desktop editor windows

**EV2-001–063 delivered; later workflows below remain design targets.**
The [progress log](progress.md) and [native gate](native-verification.json) record
the first usable frontend and its untested monitor/platform configurations.
This document refines the
[Editor v2 roadmap](README.md) around the requested workflow: keep the simulation
viewport on one monitor and edit entities, components, systems and the world in
independent desktop windows on other monitors.

The intended result is five ordinary desktop windows belonging to one running
editor: **Simulation**, **Entities**, **Components**, **Systems** and **World**.
Each can be moved, resized, minimized and brought forward independently. Moving a
window to another monitor must not create another simulation or another project.

## Frontend decision and prototype

Recommend **PySide6 with Qt Widgets** for the first native-window prototype.
Qt documents `QMainWindow` as a top-level widget, and its close-event API allows
the application to refuse a close before the window disappears. These are useful
building blocks for the requested window and unsaved-work behavior; they do not
prove this application's integration works yet.
[Qt QMainWindow](https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QMainWindow.html),
[Qt QCloseEvent](https://doc.qt.io/qtforpython-6/PySide6/QtGui/QCloseEvent.html).

The existing Dear PyGui frontend has one OS viewport containing editor panels.
Dear PyGui explicitly distinguishes the OS viewport from its internal windows.
Making those panels float inside that viewport would not meet this request.
[Dear PyGui viewport documentation](https://dearpygui.readthedocs.io/en/latest/documentation/viewport.html).

Before porting all controls, prove that a small PySide6 host can open the five
native windows, move them between available monitors, share one selection and
command history, display the current renderer's image and cancel a dirty native
close. Record display scaling, keyboard focus, image-coordinate conversion and
window placement behavior. A toolkit choice follows that evidence and the
chosen dependencies' installation and distribution constraints.

This is a frontend migration proposal. Keep the engine, world model, headless
editor commands, scene formats and existing tests. Reuse the viewport renderer's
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
row exposes name, enabled state, module, frequency, documentation, reads/writes,
source location and available timing samples. Show effective eligibility:
disabled system, disabled owning module or a frequency-skipped tick are different
states. Reads/writes are descriptive metadata, not enforced dependencies.

Initial editable controls use the existing command contracts: enable/disable a
system, enable/disable an installed module and change numeric order. Order is
resolved by **stage, numeric order, then registration sequence**. A within-stage
reorder control must display the resulting order. Crossing a stage boundary must
not look like an ordinary reorder if it changes different execution semantics.

Editing **stage** and **every N ticks** is proposed additional work, delivered
only after all of the following exist:

- Validated undoable commands: a known stage and a positive integer frequency.
- Correct scheduler cache invalidation and visible effective execution order.
- Versioned scene metadata for these overrides, with compatibility rules for
  missing systems and code reload. Current order overrides alone are insufficient.
- Snapshot/history behavior that restores the scheduling values, plus actual
  execution and save/reopen tests.

The window must distinguish scene scheduling overrides from Python decorator
defaults. Reset to code defaults is an explicit action. Module setup options
remain read-only unless a module has a validated reconfiguration contract;
editing an options dictionary does not necessarily rerun its setup code.

For executable system logic, provide a readable source view and Open in external
editor first. A later embedded source draft can edit an explicitly chosen,
trusted project plugin file. Display the actual path, ownership and disk-change
status. Do not offer form-based rewriting of built-in engine files.

**Save source** writes the file after checking for external changes. It does not
execute the new code. **Reload plugin** is a separate, explicit action, available
while stopped, with diagnostics and the existing rollback/history rules. If a
source draft is unsaved, offer Save and reload or Cancel before reload. A syntax
check may report syntax errors, but it cannot certify that plugin execution is
safe or correct. These are trusted Python plugins, with the same execution
authority as the current loader.

Show when disk source differs from loaded code. A successful reload may replace
component classes and clear incompatible undo history; explain that result and
invalidate affected drafts across all windows. A failed reload keeps the prior
live world/registrations and reports the error. Saving a source file is a file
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
If it has an unapplied draft or unsaved source, offer Apply/Save, Discard or
Cancel using the correct terminology. Cancel leaves the window and its contents
alive. A clean editor window may hide and later reopen without altering the
world, selection or simulation timer. Closing it does not save the scene or quit
the application.

Closing Simulation, choosing Quit or replacing a scene invokes one controller
workflow across all windows. List pending scene drafts, dirty scene data and
unsaved source files separately. Pause simulation advancement while resolving
the global decision; Cancel restores the previous run/pause state without losing
the pre-preview edit snapshot. Exit is accepted only after required saves have
succeeded or the user explicitly discards the listed work. Forced process
termination remains a recovery case, not a cancellable close guarantee.

Use these distinct save meanings:

| Action | Contract |
| --- | --- |
| Save scene | Save committed authored scene data. If scene drafts exist, show that they are unapplied and offer review/apply or cancel. |
| Apply | Validate a scene draft and commit one undoable edit; it does not itself write the scene file. |
| Save source | Write the selected plugin source file; do not reload it. |
| Save All | Review all drafts and dirty files, Apply accepted scene drafts, then save the scene and accepted source files with per-item outcomes. |
| Reload plugin | Execute the explicitly requested saved trusted plugin through the existing loader; never run automatically because Save All was used. |

Save All validates accepted drafts before mutation and checks source file hashes
before overwriting externally modified files. Source Save conflict choices must
include reviewing/reloading disk contents rather than silently replacing them.
Keep successful scene edits undoable if later file writing fails; retain dirty
state and failed drafts/files so the user can retry. A failure never completes
the pending exit or scene replacement.

Saving multiple unrelated paths is not automatically an all-or-nothing filesystem
transaction. Define staging/commit/recovery behavior for the project's owned
scene, schema and layer members, report individual source-file outcomes, and
test failures between writes. Do not claim that every previous file is preserved
after every possible failure unless the implemented transaction proves it.
Recovery captures committed authoring state separately from manual saves. If
unapplied form/source drafts are not yet recoverable, say so visibly instead of
implying autosave protects them.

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

The complete desktop release should demonstrate this story. The initial native
foundation gate covers ported supported controls and shared-window behavior;
advanced migrations, source authoring and recovery are verified after their
respective roadmap steps, before the final release gate.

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
   Exercise stage/frequency only once their new contracts have been delivered.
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
milestone. This document proposes that work and does not report it completed.
