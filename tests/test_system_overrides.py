"""Versioned scene schedules validate whole batches and retain portable source identity."""
from copy import deepcopy
import json
import shutil

import pytest

from simworld import World
from simworld.editor import EditorSession, SceneError, world_fingerprint
from simworld.editor.project import ProjectManager
from simworld.editor.recovery import RecoveryStore, capture_recovery
from simworld.editor.scenes import scene_from_dict, scene_to_dict
from simworld.system_overrides import (apply_system_overrides, collect_system_overrides,
                                       prepare_system_overrides, system_source_identity)


SOURCE = '''from simworld import system
@system(stage='update', order=4, every=0)
def pulse(world):
    world.resources.setdefault('trace', []).append(world.tick)
'''


def configured_world():
    world = World(seed=80)
    session = EditorSession(world)
    session.set_system_stage("brain_system", "late")
    session.set_system_every("brain_system", 3)
    session.set_system_order("brain_system", 8)
    session.set_system_every("spatial_sync", 2)
    return session


def state(world):
    return (world_fingerprint(world), world.scheduler._seq, list(world.scheduler.stages),
            [(key, id(sd), id(sd.fn), sd.seq, sd.base_stage, sd.base_order, sd.base_every)
             for key, sd in world._systems.items()])


def test_collect_is_detached_records_only_changes_and_never_executes_or_changes_world():
    session = configured_world()
    world = session.world
    before, token = state(world), session.history.token
    data = collect_system_overrides(world)
    assert data["version"] == 1 and list(data["systems"]) == ["spatial_sync", "brain_system"]
    record = data["systems"]["brain_system"]
    assert record["defaults"] == {"stage": "decide", "order": 0, "every": 1}
    assert record["values"] == {"stage": "late", "order": 8., "every": 3}
    assert record["source"] == {"module": "core", "python_module": "simworld.brains", "qualname": "brain_system"}
    record["values"]["every"] = 99
    assert state(world) == before and session.history.token == token


def test_scene_v1_writer_keeps_matching_legacy_view_and_reopens_actual_schedule():
    session = configured_world()
    data = scene_to_dict(session.world, editor={"system_schedule": "stale", "system_order": {"stale": 9}})
    assert data["scene_version"] == 1
    assert data["editor"]["system_order"] == {"brain_system": 8.}
    assert data["editor"]["system_schedule"]["version"] == 1
    restored, metadata = scene_from_dict(json.loads(json.dumps(data)))
    assert world_fingerprint(restored) == world_fingerprint(session.world)
    assert restored._systems["brain_system"].base_stage == "decide"
    assert restored._systems["brain_system"].base_every == 1
    assert collect_system_overrides(restored) == metadata["system_schedule"]
    names = [sd.name for sd in restored.scheduler.ordered()]
    assert names.index("brain_system") > names.index("action_system")


def test_legacy_order_only_and_old_no_override_scenes_continue_loading():
    data = scene_to_dict(World())
    data["editor"].pop("system_schedule")
    data["editor"]["system_order"] = {"brain_system": -20}
    restored, _ = scene_from_dict(data)
    assert restored._systems["brain_system"].order == -20
    assert restored._systems["brain_system"].stage == "decide" and restored._systems["brain_system"].every == 1
    data["editor"].pop("system_order")
    restored, _ = scene_from_dict(data)
    assert collect_system_overrides(restored) == {"version": 1, "systems": {}}


@pytest.mark.parametrize("damage", ["version", "bool_version", "top_key", "systems_shape", "record_key", "source_key",
                                    "source_owner", "default_keys", "value_key", "missing_system", "missing_stage",
                                    "frequency_bool", "frequency_zero", "frequency_float", "order_nan", "default_nan",
                                    "default_shape", "default_changed", "redundant"])
def test_invalid_full_override_batch_changes_no_prefix_or_scheduler_cache(damage):
    session = configured_world()
    payload = collect_system_overrides(session.world)
    world = World(seed=80)
    record = payload["systems"]["brain_system"]
    if damage == "version":
        payload["version"] = 2
    elif damage == "bool_version":
        payload["version"] = True
    elif damage == "top_key":
        payload["unknown"] = 1
    elif damage == "systems_shape":
        payload["systems"] = []
    elif damage == "record_key":
        record["unknown"] = 1
    elif damage == "source_key":
        record["source"]["path"] = "/not/a/portable/identity"
    elif damage == "source_owner":
        record["source"]["module"] = "replacement"
    elif damage == "default_keys":
        record["defaults"].pop("every")
    elif damage == "value_key":
        record["values"]["enabled"] = False
    elif damage == "missing_system":
        payload["systems"]["missing"] = payload["systems"].pop("brain_system")
    elif damage == "missing_stage":
        record["values"]["stage"] = "missing"
    elif damage.startswith("frequency_"):
        record["values"]["every"] = {"frequency_bool": True, "frequency_zero": 0, "frequency_float": 2.0}[damage]
    elif damage == "order_nan":
        record["values"]["order"] = float("nan")
    elif damage == "default_nan":
        record["defaults"]["every"] = float("nan")
    elif damage == "default_shape":
        record["defaults"]["every"] = []
    elif damage == "default_changed":
        record["defaults"]["every"] = 5
    else:
        record["values"]["every"] = 1
    world.scheduler.ordered()
    before, cached = state(world), world.scheduler._sorted
    with pytest.raises(ValueError):
        apply_system_overrides(world, payload)
    assert state(world) == before and world.scheduler._sorted is cached
    assert world._systems["spatial_sync"].every == 1  # First, valid record never applied.


@pytest.mark.parametrize("legacy", [{"brain_system": 7}, {}, {"brain_system": 8, "spatial_sync": 7}])
def test_scene_rejects_ambiguous_disagreeing_legacy_view(legacy):
    data = scene_to_dict(configured_world().world)
    data["editor"]["system_order"] = legacy
    with pytest.raises(SceneError, match="conflicts"):
        scene_from_dict(data)


def test_versioned_metadata_without_compatibility_view_and_missing_source_stage_are_explicit():
    data = scene_to_dict(configured_world().world)
    data["editor"].pop("system_order")
    restored, _ = scene_from_dict(data)
    assert restored._systems["brain_system"].every == 3
    world = World()
    world.scheduler.add_stage("memory_only", before="update")
    EditorSession(world).set_system_stage("brain_system", "memory_only")
    with pytest.raises(SceneError, match="brain_system.*stage.*missing"):
        scene_from_dict(scene_to_dict(world))


@pytest.mark.parametrize("source_default", [0, -3])
def test_project_move_save_reopen_and_step_stop_preserve_legacy_source_frequency_override(tmp_path, source_default):
    project = ProjectManager.create(tmp_path / "original")
    project.new_plugin_file("pulse", SOURCE.replace("every=0", f"every={source_default}"))
    session = EditorSession()
    session.open_project(project.root)
    session.set_system_stage("pulse", "late")
    session.set_system_every("pulse", 3)
    session.set_system_order("pulse", 9)
    path = session.save_scene(project.scene_path("main"))
    record = json.loads(path.read_text())["editor"]["system_schedule"]["systems"]["pulse"]
    assert record["defaults"] == {"stage": "update", "order": 4, "every": source_default}
    assert str(project.root) not in json.dumps(record)
    before = world_fingerprint(session.world)
    moved = tmp_path / "moved"
    shutil.move(project.root, moved)
    reopened = EditorSession()
    reopened.open_project(moved)
    reopened_before = world_fingerprint(reopened.world)
    # The loaded plugin file correctly moves with the project; that absolute
    # runtime location is separate from portable source/override identity.
    assert reopened_before["modules"]["plugin:pulse"]["options"]["file"] == str(moved / "plugins" / "pulse.py")
    comparable = deepcopy(reopened_before)
    comparable["modules"]["plugin:pulse"]["options"].pop("file")
    before["modules"]["plugin:pulse"]["options"].pop("file")
    assert comparable == before
    assert reopened.world._systems["pulse"].base_every == source_default
    for _ in range(4):
        reopened.step_once()
    assert reopened.world.resources["trace"] == [0, 3]
    reopened.stop()
    assert world_fingerprint(reopened.world) == reopened_before


def test_recovery_roundtrip_retains_schedule_overrides_without_changing_manual_scene(tmp_path):
    session = configured_world()
    manual = tmp_path / "manual.scene.json"
    session.save_scene(manual)
    original_bytes = manual.read_bytes()
    session.set_system_every("brain_system", 7)
    store = RecoveryStore(tmp_path / "recovery")
    store.write(capture_recovery(session))
    expected = world_fingerprint(session.world)
    restored = EditorSession()
    restored.restore_recovery(store, session.document_id)
    assert world_fingerprint(restored.world) == expected
    assert restored.world._systems["brain_system"].every == 7 and restored.dirty
    assert manual.read_bytes() == original_bytes
