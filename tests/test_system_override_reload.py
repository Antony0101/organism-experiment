"""Source schedule conflicts reject inside the engine registration rollback."""
from copy import deepcopy

import pytest

from simworld import COMPONENTS, PluginError, World
from simworld.editor import EditorSession, SceneError, world_fingerprint
from simworld.editor.scenes import scene_from_dict, scene_to_dict


def source(*, stage="update", order=5, every=2, body="old", pulse=True, function="pulse", add_stage=False):
    extra = ("from simworld.plugin import current_world\n"
             "owner = current_world()\n"
             "if 'custom' not in owner.scheduler.stages:\n"
             "    owner.scheduler.add_stage('custom', before='update')\n") if add_stage else ""
    declaration = (f"@system(name='pulse', stage={stage!r}, order={order}, every={every})\n"
                   f"def {function}(world):\n"
                   f"    world.resources.setdefault('trace', []).append(({body!r}, world.tick))\n") if pulse else ""
    return ("from simworld import system, component\n" + extra +
            "@component\nclass OverrideReloadData:\n    value: int = 1\n" +
            declaration + "@system(order=10)\ndef other(world):\n    pass\n")


def loaded(tmp_path):
    path = tmp_path / "schedule.py"
    path.write_text(source())
    world = World(seed=80)
    world.load_plugins(tmp_path)
    entity = world.spawn(COMPONENTS.get("OverrideReloadData").cls(12))
    return world, path, entity


def snapshot(world):
    return (world_fingerprint(world), list(COMPONENTS.items()), list(world.scheduler.systems.items()),
            [(name, sd.seq, id(sd), id(sd.fn)) for name, sd in world._systems.items()],
            list(world.modules.items()), world.scheduler._seq, list(world.scheduler.stages),
            deepcopy(world.events.handlers), list(world.actions.defs.items()))


@pytest.mark.parametrize("property,value,changed", [
    ("stage", "late", {"stage": "sense"}),
    ("order", 99, {"order": 7}),
    ("every", 3, {"every": 4}),
])
def test_changed_overridden_source_default_rolls_back_all_registrations_and_added_stage(tmp_path, clean_components, monkeypatch,
                                                                                      property, value, changed):
    world, path, entity = loaded(tmp_path)
    setattr(world._systems["pulse"], property, value)
    world.modules["plugin:schedule"].options["applied_identity_probe"] = "old"
    original_module, original_component = world.modules["plugin:schedule"], world.get(entity, "OverrideReloadData")
    stages, systems = world.scheduler.stages, world.scheduler.systems
    world.scheduler.ordered()
    original_order, before = [sd.name for sd in world.scheduler.ordered()], snapshot(world)
    migrations = []
    monkeypatch.setattr(world, "_migrate_reloaded_components", lambda *args: migrations.append(args))
    path.write_text(source(add_stage=True, body="replacement", **changed))
    with pytest.raises(PluginError, match=f"pulse.*{property}.*source default changed"):
        world.reload_plugin("schedule")
    assert snapshot(world) == before and not migrations
    assert world.modules["plugin:schedule"] is original_module
    assert original_module.options["applied_identity_probe"] == "old"
    assert world.get(entity, "OverrideReloadData") is original_component
    assert world.scheduler.stages is stages and "custom" not in stages
    assert world.scheduler.systems is systems and world.scheduler._sorted is None
    assert [sd.name for sd in world.scheduler.ordered()] == original_order


@pytest.mark.parametrize("property,value,changes,expected", [
    ("stage", "late", {"order": 7, "every": 4}, ("late", 7, 4)),
    ("order", 99, {"stage": "sense", "every": 4}, ("sense", 99., 4)),
    ("every", 3, {"stage": "sense", "order": 7}, ("sense", 7, 3)),
])
def test_only_overridden_property_requires_same_source_default_others_adopt_changes(tmp_path, clean_components,
                                                                                  property, value, changes, expected):
    world, path, entity = loaded(tmp_path)
    setattr(world._systems["pulse"], property, value)
    world._systems["other"].enabled = False
    world.modules["plugin:schedule"].enabled = False
    path.write_text(source(body="new", **changes))
    world.reload_plugin("schedule")
    pulse = world._systems["pulse"]
    assert (pulse.stage, pulse.order, pulse.every) == expected
    assert (pulse.base_stage, pulse.base_order, pulse.base_every) == (
        changes.get("stage", "update"), changes.get("order", 5), changes.get("every", 2))
    assert not world._systems["other"].enabled and not world.modules["plugin:schedule"].enabled
    assert world.get(entity, "OverrideReloadData").value == 12
    world.step()
    assert "trace" not in world.resources
    world.modules["plugin:schedule"].enabled = True
    for _ in range(4):
        world.step()
    assert all(body == "new" for body, tick in world.resources["trace"])


@pytest.mark.parametrize("change", ["missing", "renamed_function"])
def test_missing_overridden_system_or_changed_function_identity_rejects_atomically(tmp_path, clean_components, change):
    world, path, _ = loaded(tmp_path)
    world._systems["pulse"].every = 3
    before = snapshot(world)
    path.write_text(source(pulse=change != "missing", function="replacement" if change == "renamed_function" else "pulse"))
    with pytest.raises(PluginError, match="pulse.*missing|pulse.*source ownership changed"):
        world.reload_plugin("schedule")
    assert snapshot(world) == before


def test_removed_unoverridden_system_is_allowed_and_compatible_body_edit_runs(tmp_path, clean_components):
    world, path, _ = loaded(tmp_path)
    path.write_text(source(body="compatible"))
    world.reload_plugin("schedule")
    world.step()
    assert world.resources["trace"] == [("compatible", 0)]
    path.write_text(source(pulse=False))
    assert world.reload_plugin("schedule") == ["other"] and "pulse" not in world._systems


def test_custom_stage_must_be_registered_by_source_on_scene_reopen(tmp_path, clean_components):
    path = tmp_path / "schedule.py"
    path.write_text(source(add_stage=True))
    world = World()
    world.load_plugins(tmp_path)
    EditorSession(world).set_system_stage("pulse", "custom")
    data = scene_to_dict(world)
    restored, _ = scene_from_dict(data, plugins=[tmp_path])
    assert restored._systems["pulse"].stage == "custom"
    path.write_text(source())
    with pytest.raises(SceneError, match="pulse.*stage.*missing"):
        scene_from_dict(data, plugins=[tmp_path])
