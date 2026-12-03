"""Retention protects current recovery and never traverses foreign content."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import subprocess
import sys
from uuid import uuid4

import pytest

from simworld import Position, World
from simworld.editor import EditorSession, SceneError
from simworld.editor.desktop import DesktopController
from simworld.editor.recovery import AutosaveScheduler, RecoveryCapture, RecoveryStore, capture_recovery
from simworld.editor.recovery_retention import cleanup_saved, prune_store
from simworld.editor import recovery_retention
from simworld.editor.save_transaction import locked

NOW = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)


def _generation(store, session, days_ago=0):
    capture = capture_recovery(session)
    manifest = deepcopy(capture.manifest)
    manifest["captured_at"] = (NOW - timedelta(days=days_ago)).isoformat()
    return store.write(RecoveryCapture(manifest, capture.members))


def _session(name="untitled"):
    session = EditorSession(World(2, 2))
    session.scene_name = name
    session.world.define_layer("heat", default=2)
    return session


def test_count_limit_keeps_current_and_newest_generations_per_document(tmp_path):
    store = RecoveryStore(tmp_path)
    first, second = _session("first project"), _session("second project")
    histories = [[_generation(store, session, age) for age in (8, 7, 6, 5, 4, 3, 2, 1)]
                 for session in (first, second)]

    report = prune_store(store, max_generations=3, max_age_days=30, now=NOW)

    assert not report["errors"]
    assert set(report["removed"]) == {p for history in histories for p in history[:-3]}
    for session, history in zip((first, second), histories):
        assert all(path.is_dir() for path in history[-3:])
        assert all(not path.exists() for path in history[:-3])
        assert store.current(session.document_id).manifest["bundle_id"] == history[-1].name
    assert len(store.discover()) == 2


def test_age_limit_keeps_only_usable_untitled_current_even_if_expired(tmp_path):
    store = RecoveryStore(tmp_path)
    first, second = _session(), _session()
    histories = [[_generation(store, session, age) for age in (120, 90, 60)]
                 for session in (first, second)]

    report = prune_store(store, max_generations=5, max_age_days=30, now=NOW)

    assert len(report["removed"]) == 4 and not report["errors"]
    for session, history in zip((first, second), histories):
        assert history[-1].is_dir()
        assert store.current(session.document_id).manifest["scene_name"] == "untitled"
    assert {entry.document_id for entry in store.discover()} == {first.document_id, second.document_id}


def test_age_cutoff_is_inclusive_and_current_is_protected_after_clock_reversal(tmp_path):
    store, source = RecoveryStore(tmp_path), _session()
    expired = _generation(store, source, 30 + 1 / 86400)
    boundary = _generation(store, source, 30)
    recent = _generation(store, source, 1)
    current = _generation(store, source, 80)

    report = prune_store(store, max_generations=5, max_age_days=30, now=NOW)

    assert report["removed"] == [expired]
    assert boundary.exists() and recent.exists() and current.exists()
    report = prune_store(store, max_generations=1, max_age_days=0, now=NOW)
    assert set(report["removed"]) == {boundary, recent}
    assert store.current(source.document_id).manifest["bundle_id"] == current.name


def test_retention_preserves_foreign_corrupt_or_symlink_content(tmp_path):
    store, source = RecoveryStore(tmp_path / "recovery"), _session()
    corrupt = _generation(store, source, 100)
    (corrupt / "layers.npz").write_bytes(b"corrupt archive")
    extra = _generation(store, source, 90)
    (extra / "my-notes.txt").write_text("human-owned notes")
    linked_member = _generation(store, source, 80)
    outside = tmp_path / "outside"
    outside.mkdir()
    unrelated = outside / "user-scene.json"
    unrelated.write_text("do not remove")
    (linked_member / "scene.scene.json").unlink()
    (linked_member / "scene.scene.json").symlink_to(unrelated)
    current = _generation(store, source, 1)
    bundles = current.parent
    stage = bundles / ("." + uuid4().hex + ".tmp")
    stage.mkdir()
    (stage / "scene.scene.json").write_text("unfinished stage")
    trash = bundles / (".retention-trash-" + uuid4().hex)
    trash.mkdir()
    (trash / "keep-for-inspection").write_text("interrupted cleanup")
    linked_bundle = bundles / uuid4().hex
    linked_bundle.symlink_to(outside, target_is_directory=True)
    linked_document = store.root / uuid4().hex
    linked_document.symlink_to(outside, target_is_directory=True)
    foreign = store.root / "not-owned"
    foreign.mkdir()
    (foreign / "notes.txt").write_text("unrelated")

    report = prune_store(store, max_generations=1, max_age_days=0, now=NOW)

    assert not report["removed"] and report["errors"]
    assert all(path.exists() for path in (corrupt, extra, linked_member, current, stage, trash, foreign))
    assert linked_bundle.is_symlink() and linked_document.is_symlink()
    assert unrelated.read_text() == "do not remove"
    assert (extra / "my-notes.txt").read_text() == "human-owned notes"
    assert store.current(source.document_id).manifest["bundle_id"] == current.name


def test_generation_identity_mismatch_is_preserved(tmp_path):
    store, source = RecoveryStore(tmp_path), _session()
    wrong_identity = _generation(store, source, 60)
    manifest_path = wrong_identity / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["document_id"] = uuid4().hex
    manifest_path.write_text(json.dumps(manifest))
    _generation(store, source, 1)

    report = prune_store(store, max_generations=1, max_age_days=0, now=NOW)

    assert wrong_identity.exists() and not report["removed"]
    assert any("identity" in error for error in report["errors"])


def test_corrupt_current_pointer_prevents_pruning_other_usable_generations(tmp_path):
    store, source = RecoveryStore(tmp_path), _session()
    old = _generation(store, source, 60)
    current = _generation(store, source, 1)
    (store.root / source.document_id / "current.json").write_text("invalid pointer")

    report = prune_store(store, max_generations=1, max_age_days=0, now=NOW)

    assert not report["removed"] and report["errors"]
    assert old.exists() and current.exists()


def test_saved_cleanup_dismisses_current_and_prunes_only_its_document(tmp_path):
    store = RecoveryStore(tmp_path)
    source, other = _session("saved"), _session("different project")
    old, current = [_generation(store, source, age) for age in (2, 1)]
    others = [_generation(store, other, age) for age in (9, 8, 7)]
    pointer = (store.root / source.document_id / "current.json").read_bytes()

    report = cleanup_saved(store, source.document_id)

    assert report["removed"] == [old] and not report["errors"]
    assert current.exists() and all(path.exists() for path in others)
    assert store.current(source.document_id).manifest["bundle_id"] == current.name
    assert (store.root / source.document_id / "current.json").read_bytes() == pointer
    assert {entry.document_id for entry in store.discover()} == {other.document_id}
    next_generation = _generation(store, source)
    assert next_generation.exists()
    assert source.document_id in {entry.document_id for entry in store.discover()}


def test_interrupted_cleanup_detaches_only_old_generation(tmp_path, monkeypatch):
    store, source = RecoveryStore(tmp_path), _session()
    old = _generation(store, source, 60)
    current = _generation(store, source, 1)
    def interrupted(event, path):
        assert event == "detached" and path.name.startswith(".retention-trash-")
        raise OSError("interrupted retention")
    monkeypatch.setattr(recovery_retention, "retention_checkpoint", interrupted)

    report = prune_store(store, max_generations=1, max_age_days=0, now=NOW)

    assert report["errors"] and not old.exists() and current.exists()
    assert store.current(source.document_id).manifest["bundle_id"] == current.name
    detached = list(current.parent.glob(".retention-trash-*"))
    assert len(detached) == 1 and (detached[0] / "layers.npz").is_file()
    # A later cleanup does not guess ownership of interrupted recursive cleanup.
    assert not prune_store(store, max_generations=1, now=NOW)["removed"]
    assert detached[0].exists()


def test_other_process_holding_document_lock_prevents_retention(tmp_path):
    store, source = RecoveryStore(tmp_path), _session()
    old = _generation(store, source, 60)
    current = _generation(store, source, 1)
    code = """
import json, sys
from simworld.editor.recovery import RecoveryStore
from simworld.editor.recovery_retention import prune_store
report = prune_store(RecoveryStore(sys.argv[1]), max_generations=1, max_age_days=0)
print(json.dumps({'removed': len(report['removed']), 'errors': report['errors']}))
"""
    with locked(store.root / source.document_id):
        process = subprocess.run([sys.executable, "-c", code, str(store.root)],
                                 text=True, capture_output=True, timeout=20)
    assert process.returncode == 0, process.stderr
    report = json.loads(process.stdout)
    assert report["removed"] == 0 and any("busy" in error for error in report["errors"])
    assert old.exists() and current.exists()
    assert store.current(source.document_id).manifest["bundle_id"] == current.name


@pytest.mark.parametrize("options", [
    {"max_generations": 0}, {"max_generations": True}, {"max_generations": 1.5},
    {"max_age_days": -1}, {"max_age_days": float("inf")}, {"max_age_days": True},
    {"now": datetime(2026, 12, 2)},
])
def test_invalid_retention_limits_make_no_filesystem_changes(tmp_path, options):
    store = RecoveryStore(tmp_path / "missing")
    with pytest.raises(ValueError):
        prune_store(store, **options)
    assert not store.root.exists()


def test_manual_save_failure_and_cancellation_preserve_recovery(tmp_path, monkeypatch):
    from simworld.editor import scenes
    session = _session()
    controller = DesktopController(session)
    store = RecoveryStore(tmp_path / "recovery")
    autosave = AutosaveScheduler(controller, store, debounce=0)
    try:
        entity = controller.perform(session.create_entity)
        assert autosave.poll()
        before = store.current(session.document_id)
        def failed_save(*args, **kwargs):
            raise SceneError("injected manual save failure")
        monkeypatch.setattr(scenes, "save_scene", failed_save)
        with pytest.raises(SceneError):
            controller.perform(session.save_scene, tmp_path / "manual.scene.json")
        assert session.dirty
        assert store.current(session.document_id).manifest == before.manifest
        assert any(entry.document_id == session.document_id for entry in store.discover())
        controller.perform(session.report_save, "canceled", "Save canceled")
        assert any(entry.document_id == session.document_id for entry in store.discover())
        assert session.world.get(entity, Position) is not None
    finally:
        autosave.close()
        controller.close()


def test_durable_manual_save_hides_current_recovery_and_cancels_pending(tmp_path):
    session = _session()
    controller = DesktopController(session)
    store = RecoveryStore(tmp_path / "recovery")
    autosave = AutosaveScheduler(controller, store, debounce=0)
    try:
        controller.perform(session.create_entity)
        assert autosave.poll()
        before = store.current(session.document_id)
        controller.perform(session.create_entity)
        assert autosave.deadline is not None
        controller.perform(session.save_scene, tmp_path / "manual.scene.json")
        assert not session.dirty and autosave.deadline is None
        assert not any(entry.document_id == session.document_id for entry in store.discover())
        assert store.current(session.document_id).manifest == before.manifest
        assert not autosave.poll()
    finally:
        autosave.close()
        controller.close()


@pytest.mark.parametrize("newer_original_generation", [False, True])
def test_recovered_manual_save_cleans_only_unchanged_origin_after_success(
        tmp_path, monkeypatch, newer_original_generation):
    from simworld.editor import scenes
    store = RecoveryStore(tmp_path / "recovery")
    source = _session("recovery origin")
    source.create_entity()
    origin = capture_recovery(source)
    store.write(origin)
    current = _session()
    controller = DesktopController(current)
    autosave = AutosaveScheduler(controller, store, debounce=0)
    try:
        controller.perform(current.restore_recovery, store, source.document_id)
        assert current.document_id != source.document_id and autosave.poll()
        visible = {entry.document_id for entry in store.discover()}
        assert {source.document_id, current.document_id} <= visible
        with monkeypatch.context() as patch:
            def fail(*args, **kwargs):
                raise SceneError("manual save failed after restore")
            patch.setattr(scenes, "save_scene", fail)
            with pytest.raises(SceneError):
                controller.perform(current.save_scene, tmp_path / "manual.scene.json")
        assert {entry.document_id for entry in store.discover()} == visible
        assert current.dirty
        if newer_original_generation:
            source.create_entity()
            store.write(capture_recovery(source))

        controller.perform(current.save_scene, tmp_path / "manual.scene.json")

        visible = {entry.document_id for entry in store.discover()}
        assert current.document_id not in visible
        assert (source.document_id in visible) == newer_original_generation
        assert store.current(source.document_id) is not None
        assert not current.dirty and autosave.deadline is None
    finally:
        autosave.close()
        controller.close()

