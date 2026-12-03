# B — Trust and recovery

**Complete; EV2-024–037 verified.** EV2-024–EV2-037. [Roadmap and contracts](README.md).

Begin after the [previous phase](00-desktop-windows.md) passes its gate.

Within this phase, complete each change and its verification before advancing.
The final step is the phase acceptance gate.

### EV2-024 — Define policy-cache restoration semantics

- [x] **Change:** Specify configuration edits, undo/redo and Play/Stop behavior for built-in and stateful custom policies; reproduce the current stale-cache problem.
- **Verify:** The contract distinguishes stale configuration from valid policy runtime state and has concrete behavioral examples.

### EV2-025 — Make Brain edits invalidate stale behavior

- [x] **Change:** Implement the agreed cache contract for kind/params changes with failing behavioral regressions first.
- **Verify:** A changed policy actually decides differently on the next run; unrelated field edits preserve valid caches and RNG order.

### EV2-026 — Preserve policy correctness through history and Stop

- [x] **Change:** Extend undo/redo and snapshot restoration to the agreed cache/state contract; update obsolete expectations and documentation.
- **Verify:** Repeated Play/Stop and configuration undo preserve supported stateful policies; behavior checks supplement fingerprint/store-order assertions.

### EV2-027 — Expose save outcomes clearly

- [x] **Change:** Centralize save-in-progress, success, failure and dirty-state feedback across Save, Save As and replacement workflows; identify the current multi-file write boundaries.
- **Verify:** A failed or canceled save keeps the scene dirty and alive; partial disk writes are reported honestly until the following transaction step closes that gap.

### EV2-028 — Make scene and project saves recoverable

- [x] **Change:** Stage scene, NPZ sidecars, schemas and affected project metadata under a documented commit/journal protocol; update clean state only after the whole save succeeds.
- **Verify:** Inject failures at every file boundary and interrupt the writer process; recovery exposes a complete previous or new version, never a silently mixed project. Existing formats remain loadable.

### EV2-029 — Verify native close interception

- [x] **Change:** Exercise the chosen host close lifecycle for each editor, the main window and application Quit, including repeated requests while a shared save/draft decision is pending.
- **Verify:** Window-local draft cancel and global close cancel happen before destruction; closing the final editor cannot accidentally terminate the main document.

### EV2-030 — Unify exit and scene replacement

- [x] **Change:** Route main-window close, Quit, New and Open through draft resolution and one Save/Discard/Cancel policy; keep editor-window hide/close separate.
- **Verify:** Cancel leaves all required windows/session alive; failed save aborts replacement and repeated close requests cannot bypass the pending decision.

### EV2-031 — Define recovery bundle format

- [x] **Change:** Design versioned autosave identity, scene data, schema/plugin references, sidecar manifest and serialization-coverage diagnostics.
- **Verify:** Untitled scenes have distinct identities; unsupported resources/code prerequisites are reported rather than silently promised recoverable.

### EV2-032 — Commit recovery bundles atomically

- [x] **Change:** Write recovery data to a new bundle and switch its manifest only after every required member is complete.
- **Verify:** Fault injection between each write leaves a complete previous or new bundle, including matching NPZ sidecars.

### EV2-033 — Schedule edit-only autosaves

- [x] **Change:** Trigger debounced recovery writes after completed authoring changes; suppress them during Preview and Paused runs.
- **Verify:** Autosave never changes history/dirty tokens, replaces manual saves or captures an evolving preview as the authored scene.

### EV2-034 — Discover recoverable sessions

- [x] **Change:** Find valid recovery bundles at startup and present scene name, timestamp, source path and coverage limitations.
- **Verify:** Corrupt/partial entries are identified safely; multiple projects and untitled scenes remain distinguishable.

### EV2-035 — Restore or dismiss recovery explicitly

- [x] **Change:** Load a selected recovery into a detached candidate before replacing the session; provide dismiss/keep choices.
- **Verify:** Failed recovery preserves the current world, registrations and history; recovered supported fields/order/RNG match the captured edit state.

### EV2-036 — Bound recovery retention

- [x] **Change:** Add age/count retention and manual-save cleanup rules without deleting the only usable recovery after a failed save.
- **Verify:** Pruning affects only owned recovery bundles; untitled work and the most recent valid recovery survive cleanup.

### EV2-037 — Verify the reliability milestone

- [x] **Change:** Exercise policy edits, repeated Stop, failed saves, close/cancel and interrupted-session recovery with actual GUI input.
- **Verify:** Observed results/screenshots cover supported paths; genuine failures block the milestone and platform/toolkit limitations remain explicit.

Next phase: [C — Projects and workspace](02-workspace.md).
