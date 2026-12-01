# A — Native desktop foundation

**Proposed; all steps unstarted.** EV2-001–EV2-023. [Roadmap and contracts](README.md).

Within this phase, complete each change and its verification before advancing.
The final step is the phase acceptance gate.

### EV2-001 — Record the v2 starting point

- [ ] **Change:** Inspect status, current tests, GUI tools and observed gaps; record a new implementation baseline when this step is actually started.
- **Verify:** Existing user work is preserved; versions and reproduction commands are recorded without inheriting old test counts.

### EV2-002 — Define independent-window workflows

- [ ] **Change:** Specify a main viewport and four independent desktop editors: Entities, Components, Systems and World. Define shared session/selection/history, draft ownership and window versus application close.
- **Verify:** The design explicitly supports different monitors; an in-app panel or another simulation process cannot satisfy the native-window requirement.

### EV2-003 — Prototype a native desktop host

- [ ] **Change:** Prototype PySide6 top-level windows, an existing-renderer RGB frame, text input, focus and cancelable close using disposable sample data.
- **Verify:** Five native window handles can move independently; closing one does not quit the app. Record real-window evidence and multi-monitor checks as PASS/FAIL/NOT RUN, including compositor placement limits.

### EV2-004 — Choose the host and transition boundary

- [ ] **Change:** Record prototype evidence, supported Python/Qt versions, optional dependency/launcher design and frontend migration cost; prefer PySide6 if it meets the native-window contract.
- **Verify:** Core NumPy-only installation remains possible; the current DPG launcher remains available during transition. Failed feasibility must produce a revised proposal, not silently substitute internal windows.

### EV2-005 — Reuse GUI-independent action adapters

- [ ] **Change:** Separate reusable field conversion, action availability and display models from DPG widget calls only where the native host needs them.
- **Verify:** Existing headless contracts and DPG behavior remain intact; importing core/session/adapters does not import Qt or DPG.

### EV2-006 — Create the native application controller

- [ ] **Change:** Add the optional desktop application/launcher, main viewport window and a single controller owning the existing EditorSession.
- **Verify:** One GUI event loop and one bounded advance timer own model work; opening another window cannot create another world, history or simulation clock.

### EV2-007 — Display the existing viewport renderer

- [ ] **Change:** Bridge existing RGB output to the native viewport with explicit image-buffer ownership and device-pixel coordinate rules.
- **Verify:** Known frames retain expected colors/orientation; repaint/resize does not mutate model state or read freed/reused image memory.

### EV2-008 — Route native viewport input

- [ ] **Change:** Connect existing select/paint/drag/pan/zoom workflows to native events with focus and pointer-capture guards.
- **Verify:** World coordinates agree at recorded DPI/zoom values; release outside, focus loss and Escape leave no stuck gesture or extra history entry.

### EV2-009 — Open an Entities desktop window

- [ ] **Change:** Present the current searchable hierarchy and shared selection in an independently openable Entities window.
- **Verify:** Viewport/list selection agrees, full entity generations remain exact and closing/reopening the window preserves the session.

### EV2-010 — Add entity lifecycle controls

- [ ] **Change:** Expose existing create/duplicate/rename/parent/delete workflows in the Entities window through session commands.
- **Verify:** Invalid/stale targets and cycles fail without partial edits; undo from the main window restores lifecycle changes exactly.

### EV2-011 — Edit component instances in Entities

- [ ] **Change:** Port current supported instance-value and add/remove-component controls into Entities with clear entity identity.
- **Verify:** Editing Position affects the selected instance; remove-from-entity cannot delete a component definition. Field validation, undo and mode guards remain effective.

### EV2-012 — Open a Components desktop window

- [ ] **Change:** List registered component types with fields/defaults/constraints/docs, ownership and instance/prefab usage.
- **Verify:** Python-owned types are inspectable and source-linked; user schemas are identified separately and counts refresh after entity edits.

### EV2-013 — Draft user component definitions

- [ ] **Change:** Expose user-schema creation/edit/delete forms in Components with detached drafts, Apply/Cancel and affected-data summaries.
- **Verify:** Typing and cancel change no registrations; names/types/defaults validate and Python-owned types cannot be rewritten through a data-schema form.

### EV2-014 — Apply component definitions safely

- [ ] **Change:** Connect schema commands to the native window, checking affected entities and prefabs before applying or deleting a type.
- **Verify:** Supported migrations are atomic and undoable; unsupported prefab/default/reference migrations are rejected explicitly until implemented, never silently left incompatible.

### EV2-015 — Open a Systems desktop window

- [ ] **Change:** List systems by stage/order/registration sequence with module, frequency, reads/writes, documentation and source identity.
- **Verify:** Display includes disabled and module-gated systems; reads/writes are labeled declarations, not an inferred dependency scheduler.

### EV2-016 — Edit supported system configuration

- [ ] **Change:** Expose existing undoable system enable/order and module enable controls, including the effective execution sequence.
- **Verify:** Actual execution, save/reopen and undo agree with the displayed order. Stage/frequency remain visibly read-only until their later command/persistence steps.

### EV2-017 — Link system source and reload

- [ ] **Change:** Open owned Python source explicitly and expose existing plugin reload diagnostics from Systems.
- **Verify:** Source is not executed merely by viewing it; reload rollback/history limitations are visible and all windows invalidate stale class/function bindings afterward.

### EV2-018 — Open a World desktop window

- [ ] **Change:** Port editable world settings and supported JSON resources with project/scene identity and read-only runtime values.
- **Verify:** Width/height and reserved resources stay protected; seed identity is not presented as an implicit regeneration command. Changes use existing validated history.

### EV2-019 — Edit layers and terrain in World

- [ ] **Change:** Port existing layer/terrain forms and palette controls to World while keeping painting in the shared viewport.
- **Verify:** Definitions and paint options stay synchronized; invalid edits preserve data/history and visual overlay preferences do not dirty scene data.

### EV2-020 — Synchronize native views safely

- [ ] **Change:** Connect all windows to controller notifications using session/world epochs and stable logical identities; disconnect destroyed views.
- **Verify:** Edit, undo, delete, Stop, schema migration, scene replacement and reload update every affected view without duplicate callbacks or stale target mutation.

### EV2-021 — Coordinate drafts and document actions

- [ ] **Change:** Coordinate Apply/Discard/Cancel for current window-local drafts and expose a shared Save All review; resolve relevant drafts before scene Save, replacement or application Quit. Extend this coordinator to source drafts when source editing is delivered.
- **Verify:** Harmless window switching preserves typed drafts; conflicts are visible. Cancel aborts the whole operation, and Save never silently omits unapplied schema/source drafts.

### EV2-022 — Manage desktop window lifetime and placement

- [ ] **Change:** Add Window menu actions to show/raise/reopen the four editors and remember per-window size/visibility/placement where the OS permits.
- **Verify:** Closing an editor does not quit or dirty the scene; duplicate opens reuse one window. Off-screen/disconnected-display layouts have a reachable reset; exact placement limits are documented.

### EV2-023 — Verify the native-window foundation

- [ ] **Change:** Exercise five real desktop windows with entity/type/system/world changes, cross-window Undo, mode controls, close/reopen and focus switching.
- **Verify:** Independent native handles and unchanged shared-state semantics are evidenced; GUI failures block the gate and unavailable monitor/platform checks remain NOT RUN.

Next phase: [B — Trust and recovery](01-trust.md).
