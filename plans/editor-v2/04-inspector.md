# E — Entities and Components

**Complete; EV2-064–077 verified.** EV2-064–EV2-077. [Roadmap and contracts](README.md).

Begin after the [previous phase](03-authoring.md) passes its gate.

Within this phase, complete each change and its verification before advancing.
The final step is the phase acceptance gate.

### EV2-064 — Organize Entities instance editing

- [x] **Change:** Show identity and common fields first in Entities, with searchable components/fields and an explicit Open type in Components action.
- **Verify:** Search affects presentation only; focus/selection survive refreshes and the two windows never confuse type defaults with entity values.

### EV2-065 — Show field validation beside the input

- [x] **Change:** Display readable constraints and inline errors while retaining the last valid model value.
- **Verify:** Invalid numeric/text/JSON edits do not partially mutate components or destroy the typed value needed for correction.

### EV2-066 — Add reset-to-default actions

- [x] **Change:** Restore supported field/component defaults through registered metadata and command validation.
- **Verify:** Mutable defaults remain independent; one undo restores prior values and required fields without defaults are explained.

### EV2-067 — Describe multi-selection fields

- [x] **Change:** Show shared fields, mixed values and excluded/nonshared components explicitly.
- **Verify:** The Inspector never presents a primary entity value as though it belongs to every selected entity.

### EV2-068 — Apply a field to multiple entities atomically

- [x] **Change:** Commit a common supported field edit as a validated command batch.
- **Verify:** A single invalid/stale target rejects the batch; one undo/redo restores exact values and insertion order for every target.

### EV2-069 — Copy and paste component data

- [x] **Change:** Transfer registered serializable component fields with a format marker and shared validation.
- **Verify:** Pasting rejects wrong types/unknown fields without partial edits; runtime caches and generational references follow explicit policies.

### EV2-070 — Provide readable entity-reference controls

- [x] **Change:** Search targets by name, frame the chosen target and expose stale/missing references with repair choices.
- **Verify:** Full-width entity IDs remain exact and reparenting still rejects cycles; no integer widget truncates references.

### EV2-071 — Add validated policy-parameter schemas

- [x] **Change:** Describe supported built-in Brain parameters separately from component data-schema definitions.
- **Verify:** Schemas match actual supported policy constructors/defaults and custom policies retain a clearly marked advanced fallback.

### EV2-072 — Build typed Brain configuration forms

- [x] **Change:** Offer policy selection, layer/entity choices and parameter inputs through the schema and cache-aware edit commands.
- **Verify:** A user configures existing policies without raw JSON; invalid references and policy changes produce correct behavior after undo/Stop.

### EV2-073 — Add a structured rule-condition editor

- [x] **Change:** Expose supported existing rule conditions with field/operator/value controls and plain-language summaries.
- **Verify:** Output roundtrips through the existing declarative parser; unsupported expressions remain readable in an advanced view.

### EV2-074 — Add supported rule actions and presets

- [x] **Change:** Provide forms for existing rule actions/delegation and a small set of documented examples.
- **Verify:** A preset produces valid existing policy configuration; it never implies support for arbitrary visual executable logic.

### EV2-075 — Preview type migration across all usages

- [x] **Change:** In Components, show added/removed fields, affected entities/prefabs/defaults and proposed migration values before Apply/Delete.
- **Verify:** Cancel changes nothing; supported migrations cover every affected usage and exact undo restores classes, instances, prefabs and ordering. Unsupported cases reject before mutation.

### EV2-076 — Show source ownership and draft conflicts

- [x] **Change:** Connect source locations and reload diagnostics across Entities/Components/Systems; invalidate conflicting drafts visibly after reload or migration.
- **Verify:** A Python-owned type is opened in its source workflow; stale drafts cannot apply to replacement classes and failed reload preserves the model under its documented history rules.

### EV2-077 — Verify Entities and Components authoring

- [x] **Change:** Configure organisms, multi-edit values and migrate a user type using both native windows and the viewport.
- **Verify:** Real input covers supported field/reference widgets; instance-versus-type actions, cancel, conflicting drafts, behavior and exact undo are verified.

Next phase: [F — System authoring](05-systems.md).
