# D — Direct world authoring

**Complete; EV2-049–063 verified.** EV2-049–EV2-063. [Roadmap and contracts](README.md).

Begin after the [previous phase](02-workspace.md) passes its gate.

Within this phase, complete each change and its verification before advancing.
The final step is the phase acceptance gate.

### EV2-049 — Add a contextual tool bar

- [x] **Change:** Show the selected tool and only its relevant brush/selection/placement options near the viewport.
- **Verify:** Changing tools commits or cancels an in-progress gesture consistently and never creates a partial history entry.

### EV2-050 — Preview brush footprint

- [x] **Change:** Render circle/square footprint, affected bounds and current layer/value without mutating world data.
- **Verify:** Preview matches the actual floored-cell brush result at edges and different zoom levels; hovering is state/RNG neutral.

### EV2-051 — Add terrain and layer eyedropper

- [x] **Change:** Sample a hovered supported cell into the active paint value with readable layer/type feedback.
- **Verify:** Sampling handles bounds and vector/scalar restrictions without modifying the layer or history.

### EV2-052 — Add rectangle painting

- [x] **Change:** Preview and commit a rectangle on the active supported layer.
- **Verify:** Cancel changes nothing; completion is one undoable operation and restores exact bytes/order on undo.

### EV2-053 — Add line painting

- [x] **Change:** Preview and commit an interpolated line using the established brush and clipping rules.
- **Verify:** Fast drags leave no gaps, endpoints agree with the preview and each line creates one history entry.

### EV2-054 — Expose rectangular region fill

- [x] **Change:** Connect the existing region-fill capability to a visible selection and action.
- **Verify:** Only selected cells change, supported value types validate before mutation and one undo restores the entire region.

### EV2-055 — Add box selection

- [x] **Change:** Connect the existing rectangle-picking model to a visible marquee with additive selection rules.
- **Verify:** Entity visibility, boundaries, stale IDs and Shift behavior are consistent with point selection.

### EV2-056 — Move selected entities as a group

- [x] **Change:** Represent a group drag as an atomic command with a shared world-space delta.
- **Verify:** All targets validate before mutation; one undo restores exact component values/store order and a failed group move changes nothing.

### EV2-057 — Add snapping controls

- [x] **Change:** Offer explicit cell-center snapping for placement/group translation while retaining a visible unsnapped option.
- **Verify:** Preview and committed coordinates agree; group offsets and negative/outside coordinates follow documented rules.

### EV2-058 — Add a guided entity creator

- [x] **Change:** Offer common organism/marker presets and an advanced component choice through registered data definitions.
- **Verify:** Created entities have valid defaults and optional names/positions; cancel and validation failures allocate no entity.

### EV2-059 — Preview prefab placement

- [x] **Change:** Show a detached placement ghost and selected template name before a click.
- **Verify:** The ghost draws no RNG and allocates no live entity; rejected cells and absent prefabs are explained.

### EV2-060 — Place a bounded group of instances

- [x] **Change:** Support count and spacing for an explicit prefab placement batch.
- **Verify:** The whole batch validates before mutation and creates one undo entry; failures restore allocator, order and RNG state.

### EV2-061 — Preview seeded terrain generation

- [x] **Change:** Expose a small set of existing world-generation recipes in a detached preview with dimensions/seed.
- **Verify:** Previewing leaves the live world/RNG untouched; identical controls reproduce the same candidate.

### EV2-062 — Apply generated terrain as one edit

- [x] **Change:** Replace only the intended terrain/layer data using an undoable command after explicit Apply.
- **Verify:** Entities and unrelated layers remain intact; undo restores arrays, metadata and path/spatial validity.

### EV2-063 — Verify direct authoring with real gestures

- [x] **Change:** Build a small scene using previews, point/box selection, group drag, region tools and click placement.
- **Verify:** Each completed gesture is one exact undo; escape/cancel/release outside the viewport and resize cases are physically exercised.

Next phase: [E — Entities and Components](04-inspector.md).
