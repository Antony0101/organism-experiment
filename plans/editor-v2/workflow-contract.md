# Shared desktop workflow contract

EV2-002 defines the behavior to verify while implementing the
[native desktop milestone](00-desktop-windows.md). It is a target contract, not
a claim that the native UI already exists. The [window design](desktop-windows.md)
explains the intended user experience; this document fixes the decisions needed
to implement and test it.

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
- Systems initially edits existing enabled/order and module-enabled settings.
  Stage/frequency remain read-only until EV2-079–081; source drafting follows at
  EV2-082–085. Reads/writes are declarations, not dependency enforcement.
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
exceptions pause the shared session and show diagnostics. Existing snapshot
limitations and the stale Brain cache remain explicit until their owning steps;
this port cannot silently claim to repair them.

## Save, replacement and close

| Intent | Required behavior |
| --- | --- |
| Close a clean auxiliary editor | Hide/close only that view; keep the document and simulation alive |
| Close an editor with a draft | Apply/Discard/Cancel; Cancel preserves the window and its text |
| Save scene | Resolve scene drafts, request a path if needed, save committed Edit state; failure preserves prior dirty state and remains alive |
| Save All | Review accepted drafts/files, apply supported scene drafts, save with per-item outcomes; source is not automatically activated |
| Save Python source, when delivered | Check conflicts and write explicitly; separate from scene dirty state and code activation |
| Reload, when requested | Edit-only, explicit trusted-code activation; preserve documented rollback/history boundaries |
| Play with pending scene drafts | Resolve or cancel before capturing the preview snapshot |
| New/Open/main-window close/Quit | Resolve all drafts plus dirty scene state; Save/Discard/Cancel; failure or Cancel aborts the operation |

Global decisions suspend conflicting actions across all windows and pause preview
advancement. Cancel restores the previous mode/advance behavior and keeps the
pre-preview snapshot. In Preview, saving the authored scene requires returning to
Edit under an explicit decision; no implicit adoption of simulated state.
Force-kill/power loss is recovery scope, not cancelable-close behavior.

Project multi-file save consistency and edit autosave are strengthened in the
trust phase. The foundation must report existing disk/rollback limitations
truthfully rather than marking a partial write clean. Unimplemented source
drafts/autosave capabilities are not exposed as working controls.

## Acceptance cases

These are native milestone checks to implement alongside the owning steps:

1. Five distinct native handles remain one session/history/timer; independent
   move/resize and available monitor/DPI behavior are recorded.
2. Viewport selection reveals the same full ID in Entities; selecting a type in
   Components does not change that entity selection.
3. An instance edit appears in the viewport, is counted in type usages and can
   be undone from another window with exact fingerprint/store order.
4. User-schema Apply/Cancel is atomic; unsupported affected prefab cases reject;
   Python-owned types cannot be overwritten by the schema form.
5. Enabled/order/module edits match actual execution and saved-scene overrides.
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
