# F — System authoring

**Complete; EV2-078–087 verified.** EV2-078–EV2-087. [Roadmap and contracts](README.md).

Begin after the [previous phase](04-inspector.md) passes its gate.

Within this phase, complete each change and its verification before advancing.
The final step is the phase acceptance gate.

### EV2-078 — Specify system editing and ownership

- [x] **Change:** Define supported world-local stage/frequency overrides, plugin-owned source editing, file versus scene dirty state and explicit code activation.
- **Verify:** Built-ins remain inspectable; editing their implementation requires an explicit project copy/custom plugin rather than silently rewriting installed package code.

### EV2-079 — Add reversible stage and frequency edits

- [x] **Change:** Introduce validated commands for existing-stage assignment and positive-integer every changes, with scheduler-cache invalidation and unchanged tie ordering.
- **Verify:** Invalid stages/frequencies change nothing; do/undo/redo preserves actual stage/order/registration execution and supported snapshot behavior.

### EV2-080 — Persist supported system overrides

- [x] **Change:** Version scene editor metadata for stage/frequency and apply overrides after source registration under an explicit reload-conflict policy.
- **Verify:** Old scenes reopen; save/reopen and Stop preserve supported overrides. Missing systems/stages and changed plugin definitions produce actionable diagnostics without partial application.

### EV2-081 — Edit the supported schedule in Systems

- [x] **Change:** Add stage/frequency forms beside enabled/order/module controls with effective execution previews.
- **Verify:** Forms use the new commands and persistence; displayed module/frequency gates match actual tick execution, including undo and reopen.

### EV2-082 — Draft owned plugin source in Systems

- [x] **Change:** Add a basic Python text draft for a selected project plugin with path/ownership, saved-versus-applied identity and external-editor access.
- **Verify:** Typing changes no world or disk file; selection/window switching retains drafts and external changes are detected rather than overwritten silently.

### EV2-083 — Validate and save source files explicitly

- [x] **Change:** Compile a source draft for syntax without executing it, resolve external-file conflicts and replace the selected owned file atomically.
- **Verify:** Invalid syntax/failure keeps the previous file and editable draft. Saving source does not reload code or mark unrelated scene changes saved; saved-file writes have explicit history semantics.

### EV2-084 — Create a custom system from a template

- [x] **Change:** Generate a small editable @system project-plugin template with a unique name/path and valid public API imports.
- **Verify:** Cancel/conflict creates no files or registrations; the template compiles and is registered only by a later explicit Reload, with the existing loader ownership rules.

### EV2-085 — Activate source changes through Reload

- [x] **Change:** Connect Save/Reload choices and existing transactional plugin loading; reconcile persisted overrides and every open window/draft.
- **Verify:** Successful code activation changes observed execution; failed activation preserves live registrations/world while clearly showing that disk source may differ. Incompatible history invalidation is explained.

### EV2-086 — Inspect actual system execution

- [x] **Change:** Show effective run/skipped/module-gated state and available existing profiler samples in Systems without inventing data dependencies.
- **Verify:** Observed execution agrees with stage/order/frequency; inspection adds no RNG draws or extra system calls and profiling overhead is labeled.

### EV2-087 — Verify system authoring end to end

- [x] **Change:** Create a custom system, edit its source and schedule, save, reload, run, restore the edit world and reopen the project through native windows.
- **Verify:** Execution matches the authored code/configuration; syntax/runtime failure, external-file conflicts, drafts, cross-window undo and reload history boundaries are exercised physically.

Next phase: [G — Scale, accessibility and release](06-verification.md).
