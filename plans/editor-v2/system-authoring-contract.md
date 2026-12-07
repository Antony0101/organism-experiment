# System schedule and source ownership contract

EV2-078 specification, extended by the delivered template and activation
workflows in EV2-084–085. The progress log records subsequent verification.

## World-local schedule

The Systems window edits the currently registered world's system, identified by its exact registered name. Enabled, numeric order, stage and tick frequency are configuration, separate from the Python implementation. Stage must name an existing scheduler stage. An editor frequency is a positive Python integer; booleans, fractions and nonpositive values reject without mutation. Older engine definitions with `every <= 1` remain inspectable and execute each tick under the existing engine rules.

Commands retain the SystemDef object, callable, module and registration sequence. Stage/frequency edits invalidate the scheduler's ordering cache. Undo/Redo restores the exact configuration; equal edits create no history entry and do not discard Redo. Edit mode is required. Play/Step uses the committed values, and Stop restores the Edit snapshot, including schedule values, without registering or executing extra systems.

Display execution rank separately from registration sequence. Label eligibility (not guaranteed execution) as the **next pass at the current world.tick**, because the world increments tick after scheduler execution. Check system enabled, then module enabled, then frequency (`every > 1` and `tick % every != 0`). At tick zero every positive frequency is due. A preview reads metadata only; it does not execute Python, draw RNG, or invent dependencies from reads/writes declarations.

## Persistence and source changes

Keep the scene envelope version compatible with existing version 1 scenes. Introduce versioned editor schedule metadata containing only properties that differ from their source registration defaults, plus the expected source ownership/defaults. Keep accepting legacy `editor.system_order`. Apply a complete, validated override batch after registering the source systems. Missing systems/stages, invalid values, a changed owner or a changed source default for an overridden property reject with the system/property named; no prefix of an override batch is applied.

Track stage, order and frequency baselines independently from effective values. A source reload without an override adopts the new source default. An override carries forward only when its expected source baseline/owner still matches; an incompatible change rejects inside the existing registration rollback boundary. Removing an overridden system also rejects. Ordinary code-body changes with compatible registration metadata remain possible. Enabled/module gates keep their existing semantics. Arbitrary external side effects performed by Python remain outside engine rollback.

## Source ownership

Built-in/package and external-plugin source remains inspectable read-only. Editing an implementation requires a loaded project plugin, or a file actually published by this document's reviewed custom-system template workflow: its authoritative file must be a regular direct `.py` child of the current project's `plugins/` directory. Reject symlink files, symlink directories and resolved paths outside that original project. Never derive a writable filename from a system's display name. Templates use a private publication receipt for their new editable buffer; arbitrary unloaded files do not receive that grant. Inspection never rewrites installed package code.

A source buffer belongs to the opening document ID, project root, plugin registration and canonical file path. Switching selections or closing/reopening a window retains its detached text. A new document cannot retarget that buffer: keep it visible/read-only for copying or explicit discard. Source buffers are separate from scene field/schema drafts and their Apply transaction.

## Draft, disk and applied code

Show three identities: editable buffer, current disk bytes and source bytes last successfully executed by the loader. Capture the applied SHA-256 from the exact bytes read for compilation; do not infer it from the current disk file, mtime or a later-opened buffer. A failed reload keeps the old applied identity; a successful reload publishes the new identity only after the complete reload transaction succeeds, including setup, override reconciliation and component migration.

Typing changes no world, file, history or scene dirty token. Compile checks syntax without running the code. **Save source** validates ownership, syntax and the current file contents, then writes a same-directory temporary file, flushes it and atomically replaces that file while retaining its mode. Invalid syntax or failure retains the previous file and editable buffer. Unchanged saves retain the original bytes. Detect external changes by content digest even if mtime is unchanged. Never silently overwrite or recreate a missing file. Explicit Reload disk discards the buffer only after confirmation; explicit overwrite requires reviewing the current disk version and rechecking that exact digest before replacement.

File Save is outside scene Undo/Redo and does not mark scene changes clean. Scene Save/Save All does not save Python buffers. Source buffers intentionally differ from the field/schema draft resolution rules in [the shared workflow contract](workflow-contract.md): closing a source window hides and retains its buffer. Document replacement retains old buffers with their original identity. Quit separately reviews unsaved buffers with Save source, Discard, Keep open and Cancel; Keep open aborts Quit and raises the buffer; Cancel aborts without changing the current view. Quit cannot silently discard them. Disposing an already-authorized application is distinct from prompting to quit.

Saving source does not execute it, register systems, or reload a plugin. Until explicit Reload, Step/Play uses the applied code. Reload reviews exact saved bytes, current bindings and any pending text. Save and Reload may update only the disk baseline to the reviewed buffer; other binding/text changes require fresh review. Reload reviewed saved disk retains unsaved text. First activation executes only the selected owned project file. The loader consumes the exact reviewed bytes, records successful prerequisites and preserves the previous applied identity on failure. Component replacement or removed systems clears incompatible history with a diagnostic; compatible same-name changes retain it. Arbitrary in-place world changes and external effects performed by trusted Python remain outside registration rollback. An external-editor action opens only the owned source file and does not imply Save or Reload.
