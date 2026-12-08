# Scene save boundaries

EV2-027 baseline: project saves write user schemas (including deletions), scene
JSON and optional NPZ, then first-save project.json. A failure can leave earlier
files changed. Session feedback reports this explicitly until EV2-028 replaces
these writes with a recoverable commit. Save, Save As and save-before-replacement
share EditorSession.save_scene and its saving/saved/failed states; dialog cancel
does not clear dirty state or change the current path.

Recent files and desktop layout are preferences outside scene persistence.
Python source and explicit prefab-file saves are separate operations.

## EV2-028 commit and recovery

Scene and project scene saves now use one root-local journal. Project roots share
a lock across schemas, scene, NPZ and project.json; standalone saves lock the
scene directory. OS locks release on process exit. Nested readers on the owning
thread reuse the lock; another process gets an explicit busy error. Project open
and complete schema/scene loading recover under this lock before reading members.

1. Serialize every after-image before touching destinations. Recognized stale
   schema deletions are members too; unrelated JSON files are retained.
2. Write immutable before/after payloads and SHA-256 hashes into
   `.simworld-save-journal`, flushing files and directory entries. Publish its
   versioned **prepared** manifest only when all images exist.
3. Replace/delete each destination through a co-located temporary file and flush
   it. Publish a durable **committed** manifest after all members complete.
4. Only then publish in-memory project metadata and session path/clean state.
   Detach the completed journal before deleting it. Cleanup failure remains a
   successful committed save, with a retained-journal diagnostic in logging.

Recovery of a prepared transaction restores **all before-images**; recovery of
a committed transaction verifies/completes **all after-images**. Images are
copied rather than consumed, so interrupted recovery can run again. Corrupt or
missing images block loading and preserve evidence. Paths, member roles, hashes
and symlink boundaries are validated before recovery changes destinations.
The journal is a local application protocol, not a portable scene format.

Ordinary scene v1, schema v1, project v1 and NPZ formats remain unchanged. Plain
and gzip scenes sharing a stem get separate NPZ paths when needed; only recognized
archives exclusively owned by the saved scene are removed. Existing legacy NPZ
references still load. No broad directory cleanup removes unrelated files.

Fault checks cover every emitted payload/apply/manifest/cleanup boundary, real
writer process exit, schema deletion, first-save metadata, sidecar collisions and
corrupt journal refusal. These establish process-interruption recovery on the
tested filesystem, not physical power-loss or untested platform certification.
POSIX directory fsync is used; Windows exposes file flushing/atomic replacement
but no directory fsync through this implementation. Network filesystem lock and
durability guarantees depend on the filesystem. Retained completed trash is not
automatically pruned in this batch.

## Project commands follow-up — 8 December 2026

The Qt frontend now provides New project, Save project, Save project as and
Project settings alongside unchanged scene commands. `EditorSession.save_project`
adds recognized prefab writes/deletions to the existing scene/schema/array/meta
transaction. The journal accepts a direct `prefabs/*.json` data role, while still
rejecting executable source members. All after-images are prepared before writes;
prefab deletion removes only a matching named simworld-prefab envelope. Colliding
unrelated JSON is rejected. The session is marked clean after commit only.

New projects/copies are prepared in a temporary sibling directory. Saved owned
scenes, schemas, prefab and plugin files are copied without executing Python;
the active scene and shared data are updated there before directory publication.
No existing destination is accepted. Failures before publication remove staging
and preserve the current document. Abrupt process exit during preparation can
leave a hidden staging folder, but does not expose a partial final project.
Loaded plugin source authority is rebound only after successful publication.
Installed packages/arbitrary external resources are not bundled.

Project settings writes use the same root lock and journal for project.json,
with a stale-metadata comparison. Settings are separate from scene Undo. A
project copy explicitly reviews unsaved source buffers before using saved disk
bytes; original buffers remain retained rather than being retargeted. Ordinary
Save scene/Save All and the older explicit prefab/source APIs retain their
contracts. These additions do not change scene/project format version 1 or
retroactively change the EV2-100 release evidence.
