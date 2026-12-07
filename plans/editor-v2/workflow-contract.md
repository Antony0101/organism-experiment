# Shared desktop workflow contract

This contract began at EV2-002 and now reflects implementation through EV2-100.
All 100 steps are complete; the [local release handoff](release-handoff.md) and
[regression gate](release-regression-verification.json) record actual final results.
The [desktop guide](../../docs/desktop-guide.md) describes the delivered workflows.
[Lifetime](lifetime-verification.json), [failure boundaries](failure-boundary-verification.json)
and [native release workflows](release-native-verification.json) have fresh evidence. The [window design](desktop-windows.md)
explains the user experience, and dated verification records preserve the
evidence for each completed milestone. The
[systems batch record](systems-batch-verification.json) covers EV2-074–083;
the [system-authoring native gate](system-authoring-phase-verification.json)
passed at EV2-087 on the recorded X11 configuration.
The subsequent [EV2-084–093 batch](authoring-scale-batch-verification.json)
passed 3,693 tests without failures/skips and 102 native assertion groups.
Its scale/AT-SPI observations retain explicit API-only phases and unavailable
physical monitor, screen-reader and platform configurations.

## Document and window ownership

One application controller owns one `EditorSession`, live World, ordered entity
selection, command history, scene/project identity, preview snapshot and advance
timer. All live model access and widgets belong to the GUI owner thread.

The five roles are Simulation, Entities, Components, Systems and World. Each is
a separate native top-level OS window with its own handle, normal title bar and
independent movement/resizing/minimization. Auxiliary windows are singletons by
role. A second Open raises the existing window; Close then Open reuses or
recreates its view without duplicating subscriptions. Internal panels and copied
worlds in other processes do not satisfy this contract. Different-monitor
placement is supported through ordinary OS movement; exact restored positions
are best effort where the compositor restricts them.

## Selection and edit identity

- Entity selection is the session's ordered full generational IDs; the last
  entry is primary. Viewport and Entities selection agree.
- Choosing a component type or system changes that editor's local selection,
  not the session's entity selection. Explicit Reveal usages/Frame actions may
  change the corresponding shared selection.
- Entities edits values on component instances and attaches/removes instances.
  Components edits user-defined types and previews migrations. The UI uses
  distinct action labels for Remove from entity and Delete type.
- Python-owned types are inspected and source-linked. The schema form does not
  rewrite Python definitions. Unsupported prefab migrations reject before Apply.
- Systems edits enabled/order, an existing scheduler stage, positive integer
  tick frequency and module-enabled settings. These are reversible scene edits
  with compatible saved overrides. Its next-pass eligibility preview uses the
  current world tick and enabled/module/frequency gates; it does not execute a
  system. Reads/writes are declarations, not dependency enforcement.
- Owned-plugin source buffers support syntax checks and explicit file Save.
  Reviewed templates publish one new project file without execution. Explicit
  Reload activates exact reviewed saved bytes, with separate unsaved-buffer
  choices. Actual observed execution/timing is separate from next-pass prediction.
- World edits supported settings/resources and layer/terrain definitions.
  Dimensions/reserved runtime resources remain protected. Overlay preferences
  are separate from simulation data.

## Commands, refresh and revisions

All durable scene edits use existing validated commands/session APIs. One field commit
or completed gesture is one history action. A field commits on Enter or explicit
Apply; window focus changes do not apply complex forms automatically. Text Undo
belongs to a focused text control; scene Undo is dispatched once when no text
editor owns that shortcut. Delete cannot leak from typing into entity deletion.
Separate Enter/Apply commits seal the history merge boundary; continuous gestures
retain their deliberate merge grouping.

Plain/keypad Enter validates one field once; Escape discards only its pending
value. Delete/Duplicate shortcuts require viewport/hierarchy focus. Custom
dialogs suppress incidental first-button defaults while retaining explicit
Create/Cancel decisions and native table/multiline editing. Full-model hierarchy
keys can cross the bounded row range without weakening full-ID/document guards.

Appearance is desktop-only QSettings state. Light/High contrast and 8–22 point
fonts change retained widgets in place. Scrollable content and deferred focus
visibility do not rebind fields or invoke session edits. The shared QApplication
uses ordered live style owners and exact original restoration, including failed
construction cleanup. There is still only one simulation timer; presentation
scroll callbacks never advance the world.

A controller operation suppresses conflicting mutations and collects synchronous
session notifications until the outer operation finishes. Publish refreshed
views after commit or rollback, including the restored state after failure.
Current session callbacks can fire inside a transaction, so a native view must
not treat every topic callback as a completed durable operation.

Track a document epoch for scene replacement/restoration and a model revision
for successful changes/undo/redo/reload. Binding identities also include the full
entity ID or definition name plus its class/code identity. Re-resolve objects
when refreshing; do not retain component instances/classes as durable targets.
Revisions trigger comparison, but an unrelated edit alone need not overwrite or
invalidate a draft whose actual target/base still matches.

## Drafts and conflicts

Complex forms keep detached draft values and their target, document epoch,
schema/code identity and relevant base data. Selecting another window preserves
them. Retargeting a draft requires an explicit discard/apply decision. Selection,
delete, Undo/Redo, schema migration, Stop, scene adoption and reload revalidate
their bases. A changed or missing target makes Apply unavailable until the user
reloads current values or discards/reviews the conflict. No silent last-write win.

Validation precedes mutation. A failed Apply keeps editable input and shows the
error beside the form; it adds no successful history action and preserves prior
model state. Successful Apply clears its draft and refreshes affected views.
Where a multi-target atomic command is not yet implemented, do not display a
working batch-edit control.

## Mode and one clock

| Mode/action | Authoring | Clock and snapshot |
| --- | --- | --- |
| Edit | Validated commands allowed | No preview advancement |
| Play from Edit | Resolve pending scene drafts first | Capture one snapshot, start one controller timer |
| Preview | Read-only authoring in every window | Timer calls the session's bounded advance once |
| Pause | Still read-only | Stop advancing; retain the same preview snapshot |
| Step | Resolve pending scene drafts when invoked from Edit; then read-only | Capture preview if needed, run exactly one session step and remain Paused |
| Restore edit state | Refresh all bindings | Stop timer advancement and restore the original edit snapshot |

Window paint/refresh/open/close never calls `World.step` or adds another timer.
Minimizing an auxiliary editor does not affect simulation speed. Simulation
exceptions pause the shared session and show diagnostics. Stop restores supported
authored data, store order, RNG, policy state and schedule configuration under
the snapshot/cache contract. Unsupported runtime objects and arbitrary external
effects performed by trusted Python remain outside that guarantee.

## Save, replacement and close

| Intent | Required behavior |
| --- | --- |
| Close a clean auxiliary editor | Hide/close only that view; keep the document and simulation alive |
| Close an editor with a scene draft | Apply/Discard/Cancel; Cancel preserves the window and its text |
| Save scene | Resolve scene drafts, request a path if needed, save committed Edit state; failure preserves prior dirty state and remains alive |
| Save All | Review/apply supported scene drafts and save scene/project members; Python buffers are outside this action |
| Save Python source | Check syntax, ownership and disk conflicts, then atomically write the explicitly selected file; separate from scene dirty state and code activation |
| Reload, when requested | Edit-only, explicit trusted-code activation; preserve documented rollback/history boundaries |
| Play with pending scene drafts | Resolve or cancel before capturing the preview snapshot |
| New/Open | Resolve scene drafts and dirty scene state; retain old source buffers read-only under their original document identity |
| Main-window close/Quit | Resolve scene work and separately review unsaved source buffers; a failed save or Cancel aborts exit |

Global decisions suspend conflicting actions across all windows and pause preview
advancement. Cancel restores the previous mode/advance behavior and keeps the
pre-preview snapshot. In Preview, saving the authored scene requires returning to
Edit under an explicit decision; no implicit adoption of simulated state.
Force-kill/power loss is recovery scope, not cancelable-close behavior.

The [system-authoring contract](system-authoring-contract.md) specifies a scoped
exception for Python source buffers (EV2-082–083). They have their own file dirty
state and Save action. Closing their window hides and retains text; scene Save,
Save All and Play never apply or save it. Document replacement retains the old
buffer read-only under its original identity. Quit separately reviews unsaved
source buffers with Save source files, Discard, Keep open and Cancel; Keep open
aborts Quit and raises them. Syntax checks compile without executing Python.
Local Ctrl+S saves only that source buffer. External-change review offers Cancel,
Use reviewed disk or Overwrite reviewed file, with the exact reviewed digest
rechecked before changing the buffer/file. Missing files are not recreated.
These buffers never enter the scene draft Apply transaction or scene Undo
history. File saves are individually atomic: earlier explicit successful writes
remain if a later Quit save fails or is canceled, and Quit stays open if text
remains unsaved. Buffer discards are deferred until the exit decision commits.
Step/Play continues using applied code after a source Save. Activation review
executes exact saved bytes only after rechecking the original live/file binding.
Save and Reload requires the saved bytes to equal the reviewed buffer text;
Reload reviewed saved disk retains unsaved text. Cancel changes neither version.

Project multi-file save consistency and edit autosave use the completed trust
phase's recoverable commit protocol. Recovery captures supported committed
authoring state; unapplied forms and unsaved Python buffers are explicit
omissions. A source Save is separate from that project transaction.

## Acceptance cases

These checks belong to their recorded milestones, including the completed
EV2-087 system-authoring physical-input acceptance:

1. Five distinct native handles remain one session/history/timer; independent
   move/resize and available monitor/DPI behavior are recorded.
2. Viewport selection reveals the same full ID in Entities; selecting a type in
   Components does not change that entity selection.
3. An instance edit appears in the viewport, is counted in type usages and can
   be undone from another window with exact fingerprint/store order.
4. User-schema Apply/Cancel is atomic; unsupported affected prefab cases reject;
   Python-owned types cannot be overwritten by the schema form.
5. Enabled/order/stage/frequency/module edits match scheduler rules and
   saved-scene overrides. The next-pass preview follows current-tick gates
   without executing code; actual execution outcomes and optional timings are
   recorded separately and remain visibly historical after Restore.
6. A typed draft survives harmless window switching, but cannot apply to a
   deleted/reused entity, a replacement world or an obsolete schema class.
7. Enter/Apply, text Undo and Delete preserve input focus without duplicate scene
   actions. Leaving the viewport or switching windows settles/cancels gestures.
8. Play/Pause/Step/Restore is consistent in every view; opening more windows
   does not multiply steps, and all authoring controls enforce the same mode.
9. Closing/reopening an editor retains the document and has no subscription leak.
   Native main-window close and failed Save cannot bypass the global decision.
10. Saved geometry on a missing display falls back to reachable windows. Actual
    dual-monitor, mixed-DPI and unsupported platform cases are PASS/FAIL/NOT RUN
    separately; offscreen rendering alone is not native desktop evidence.

## Boundaries reviewed for this contract

The existing session owns model/selection/history and returns unsubscribe
callbacks. Its notifications are synchronous, its New/Open methods do not prompt,
and its one advance method already bounds catch-up. Native orchestration belongs
above those APIs. Live data mutations remain in commands; renderer/image/input
conversion stays outside engine and persistence modules. Qt imports stay in the
optional frontend. The DPG launcher remains available during migration.
