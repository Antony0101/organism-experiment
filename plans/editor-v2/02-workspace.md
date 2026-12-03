# C — Projects and workspace

**Complete; EV2-038–048 verified.** EV2-038–EV2-048. [Roadmap and contracts](README.md).

Begin after the [previous phase](01-trust.md) passes its gate.

Within this phase, complete each change and its verification before advancing.
The final step is the phase acceptance gate.

### EV2-038 — Add a welcome screen

- [x] **Change:** Offer Create world, Open project, Recent projects and Try example with short explanations.
- **Verify:** Each choice enters the correct workflow; unavailable recent paths have readable recovery choices.

### EV2-039 — Guide creation of a new world

- [x] **Change:** Collect dimensions, seed and a small template choice through validated controls and a preview summary.
- **Verify:** A user can create an empty or example world without entering JSON; cancel has no model side effects.

### EV2-040 — Make saved plugin references portable

- [x] **Change:** Write relative or omitted redundant plugin file metadata under an explicit compatibility policy; continue accepting older scenes.
- **Verify:** Save, move and reopen a project with its plugin directory; old absolute-path scenes still load through supported lookup rules.

### EV2-041 — Add scene and project pickers

- [x] **Change:** Use toolkit file/folder selectors with extension filters, clear titles and the existing typed-path fallback.
- **Verify:** Selection and cancel work for scene, project and Save As flows; validation keeps the original scene intact on failure.

### EV2-042 — Show project and scene identity

- [x] **Change:** Display project root/name, scene filename, dirty marker and last successful save in a compact status area.
- **Verify:** Unsaved scenes, standalone scenes and project scenes are clearly distinguishable after New/Open/Save As.

### EV2-043 — Add a project browser

- [x] **Change:** List scenes, prefabs, schemas and plugins by type; open supported scene entries through the existing replacement policy.
- **Verify:** Refreshing the browser preserves selection and unsaved work; missing files show useful diagnostics.

### EV2-044 — Add a searchable editor action catalog

- [x] **Change:** Describe existing actions once with label, shortcut, availability and help text; expose a keyboard-accessible search popup using those same actions.
- **Verify:** Menus, toolbar and search delegate to the same guarded session workflows; unavailable reasons are readable and typing never leaks destructive shortcuts into the scene.

### EV2-045 — Resize each desktop workspace

- [x] **Change:** Add constrained interior splitters and visibility controls within Entities, Components, Systems and World without reparenting them into one viewport.
- **Verify:** Each window remains independently movable/resizable; viewport input and readable controls survive resizing without hidden widgets capturing input.

### EV2-046 — Provide desktop workspace presets

- [x] **Change:** Persist per-window layout and Build, Inspect and Code window-set presets with Reset workspace.
- **Verify:** Restart restores a reachable supported layout; a missing monitor/compositor restriction falls back safely and preferences never dirty the scene.

### EV2-047 — Make simulation mode unmistakable

- [x] **Change:** Label Edit, Preview and Paused prominently and explain Restore edit state next to the run controls.
- **Verify:** A first-time user can identify whether changes are allowed and what Restore discards; shortcuts retain the same semantics.

### EV2-048 — Verify project workflows across desktop windows

- [x] **Change:** Create, save, move and reopen a project using real pickers and several editor windows.
- **Verify:** Every window shows the same source identity/mode; canceled replacements preserve drafts and all windows refresh after a successful replacement.

Next phase: [D — Direct world authoring](03-authoring.md).
