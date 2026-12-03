# Edit recovery bundle v1

Each successfully adopted document receives a fresh random document UUID, including
untitled scenes with identical names/data. Manual Save and Save As keep that UUID.
A captured generation receives a separate bundle UUID and UTC timestamp. Identity
never depends on a Python object id or history token saved across processes.

The `simworld-edit-recovery` version 1 manifest describes scene/source/project
identity, manual layer-save preference, format versions, embedded schema hashes,
plugin paths/current disk hashes and serialization coverage. Required members are
`scene.scene.json` and `layers.npz`; each has a byte count and SHA-256. The array
manifest records archive keys, shapes and dtypes. Scene v1 embeds schema data,
world configuration, entities/store order, settings, terrain, layers, serializable
resources, RNG and supported system enable/order overrides. NPZ references are
bundle-local. Capturing neither imports plugins nor changes manual files/history.

Coverage distinguishes omitted opaque resources from resources normalized to JSON
(tuples, arrays, dataclasses, non-string keys lose their Python types). It lists
nonserialized fields, including cached policy state. Executable definitions,
external plugin files, private runtime state, drafts, undo history, pending queues
and external side effects are not bundled. Plugin disk hashes are prerequisites,
not proof that loaded code matches the disk. Missing prerequisites are explicit.
Plain JSON data can round-trip; arbitrary Python resource types cannot be promised.

Capture is Edit-only and rejects transactions/active gestures. The original
EV2-031 bundle-description step did not implement discovery, confirmation or
retention; EV2-034–036 now provide them as described below. The original PDF
reference remains a dated snapshot.

## EV2-032 storage

`RecoveryStore(root)` writes under `<root>/<document UUID>/bundles/<bundle UUID>`.
It prepares every scene/NPZ member and the manifest in a new staging directory,
flushes each member and directory, then renames that complete generation into
place. Only afterward does it atomically replace `current.json`, containing the
generation identity and manifest hash. Previous immutable generations survive.
Writers/readers share an OS lock. Incomplete staging directories and unreferenced
complete generations never become current. Normal failed staging is cleaned;
process-exit remnants are left for future retention, not broadly swept.

`current(document_id)` validates the pointer, identities, manifest/member hashes,
archive keys/shapes/dtypes and local scene references, without loading plugins or
adopting a world. Corruption blocks reading that generation. Exceptions and real
process exit between every write/publication leave a complete previous or new
current generation. The scene/project manual-save journal is separate from these
immutable autosave bundles. The same platform/fsync limitations documented in
[the save protocol](save-protocol.md) apply.

## EV2-033 scheduling

The native editor's existing timer polls `AutosaveScheduler`; it adds no second
simulation clock. A completed authoring command, Undo/Redo or successful plugin
reload schedules recovery after two quiet seconds. History tokens and a reload
serial distinguish authored changes from simulation refreshes. Failed transactions,
selection, tools and no-op commands do not schedule recovery.

Preview and Paused suppress writes. Pending authored work survives them and can
capture the restored Edit state after Stop. Transactions, active gestures,
controller operations and modal decisions defer a due capture without dropping
it. Save cancels pending work once clean; document replacement resets the identity.
Writes preserve history, merge seals, dirty tokens, manual paths/files and recents.
Failures appear in status/logs and retry after fifteen seconds, even if more edits
arrive. The synchronous snapshot/write can pause the UI for a large scene; this
batch makes no background-write or large-world responsiveness claim.

Default bundles live in `recovery/` beside the Qt settings file (normally the
application's user configuration directory). `DesktopApp(recovery_root=...)`
can override it; tests inject temporary roots. Status reports pending, available
or failed recovery. Available captures may be older than a later manual save;
cleanup rules are defined in EV2-036. Startup recovery selection/restoration is
provided by EV2-034–035 through the separate Recovery captures dialog.

## Discovery, adoption and retention (EV2-034–036)

Startup and File → Recovery captures list complete captures with identity,
timestamp, source/project paths and resource/code limitations. Corrupt/partial
owned entries are diagnostics. Inspection does not execute Python. Keep leaves
everything available; Dismiss hides only the selected generation while retaining
its bytes. A newer generation appears again.

Restore validates the selected generation, embeds NPZ data from its own bytes and
builds a detached world/schema candidate. Metadata and all four global registry
maps are isolated until successful adoption. Failure preserves the current world,
history, selection, mode and Preview snapshot. Success adopts a fresh document
identity, associates the original source if present and marks recovered data
dirty. It never overwrites manual files automatically. Python prerequisites
require explicit approval, matching hashes and exact captured directory contents;
missing/changed/unlisted code blocks restore. External Python side effects remain
outside registration rollback.

After a capture, retention limits valid completed generations to five per document
and thirty days. The valid current generation always survives, including old or
untitled work. Corrupt pointers stop pruning that document. Unknown, corrupt,
symlink, incomplete staging and interrupted cleanup entries are preserved with
diagnostics and are outside these normal bounds. No source/project files are
swept. Deletion first detaches a validated owned generation directory atomically.

Only a confirmed successful manual save dismisses that document's current capture
and prunes older generations. The only usable capture remains on disk. Failure
or Cancel does not trigger cleanup. Saving a recovered document dismisses its
source generation only if that exact generation is still current. Cleanup
failures produce diagnostics without reporting a durable manual save as failed.
