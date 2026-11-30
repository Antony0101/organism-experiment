"""Persistence continues plugin worlds after supported successful/failed reloads."""

from copy import deepcopy
import json
import textwrap

import numpy as np
import pytest

from simworld import COMPONENTS, PluginError, Position, SerializationError, UnknownComponentError, World


COMPONENT = "SaveReloadPayload"


def plugin_source(version, *, prefab_value=None):
    schema = "legacy: int = 7" if version == 1 else "boost: float = 3.0"
    prefab_value = version if prefab_value is None else prefab_value
    return textwrap.dedent(f'''
        from simworld import component, define_field, define_prefab, on, system

        @component
        class SaveReloadPayload:
            value: float = 1.0
            updates: int = 0
            {schema}

        define_field("paint", initial={version}, max=100, decay=0.1,
                     tooltip="version {version}")
        define_prefab("actor", {{"Position": {{}}, "SaveReloadPayload": {{"value": {prefab_value}}}}})

        @system(stage="update", order=5)
        def pulse(world):
            for entity, position, payload in world.query("Position", "SaveReloadPayload"):
                payload.value += float(world.rng.uniform()) + {version}
                payload.updates += 1
                world.layers["paint"].add(position, 0.25)
                position.x = (position.x + 0.125) % world.width
                world.emit("plugin_pulse", entity=entity)

        @system(stage="update", order=15)
        def disabled_probe(world):
            world.resources["disabled_probe_ran"] = True

        @on("plugin_pulse", order=7)
        def record_pulse(world, event):
            world.resources.setdefault("pulse_events", []).append(event.entity)

        def setup(world):
            world.rng.uniform(size=3)
    ''')


def build_plugin_world(tmp_path):
    directory = tmp_path / "plugins"
    directory.mkdir()
    path = directory / "pulse.py"
    path.write_text(plugin_source(1), encoding="utf-8")
    world = World(5, 3, seed=19, modules=("resources",))
    world.load_plugins(directory)
    world.disable_module("resources")
    world.disable_system("disabled_probe")
    first = world.spawn_prefab("actor", entity_name="first", **{
        "Position.x": 0.25, "Position.y": 0.5, f"{COMPONENT}.value": 8,
    })
    second = world.spawn_prefab("actor", entity_name="second", **{
        "Position": {"x": 1.5, "y": 1.5}, COMPONENT: {"value": 12},
    })
    position = world.get(first, Position)
    world.remove(first, Position)
    world.add(first, position)
    assert list(world._stores["Position"]) == [second, first]
    assert list(world._stores[COMPONENT]) == [first, second]
    released = [world.spawn() for _ in range(3)]
    for entity in reversed(released):
        world.despawn(entity)
    world.layers["paint"].data[:] = np.arange(15).reshape(3, 5)
    world.run(3)
    return directory, path, world, first, second


def assert_exact_continuation_state(original, restored):
    left, right = original.to_dict(), restored.to_dict()
    # Required load order creates plugins before ordinary modules; only this
    # inventory-list order is metadata, rather than simulation traversal order.
    assert {entry["name"]: entry for entry in left["modules"]} == {
        entry["name"]: entry for entry in right["modules"]
    }
    left["modules"] = sorted(left["modules"], key=lambda entry: entry["name"])
    right["modules"] = sorted(right["modules"], key=lambda entry: entry["name"])
    assert left == right
    assert [(name, list(store)) for name, store in original._stores.items()] == [
        (name, list(store)) for name, store in restored._stores.items()
    ]
    assert original.entities() == restored.entities()
    assert original._alloc.to_dict() == restored._alloc.to_dict()
    assert original.rng.bit_generator.state == restored.rng.bit_generator.state
    assert [(sd.name, sd.stage, sd.order, sd.base_order, sd.enabled, sd.module)
            for sd in original.scheduler.ordered()] == [
        (sd.name, sd.stage, sd.order, sd.base_order, sd.enabled, sd.module)
        for sd in restored.scheduler.ordered()
    ]
    assert list(original.layers) == list(restored.layers)
    for name, layer in original.layers.items():
        array = restored.layers[name].data
        assert array.dtype == layer.data.dtype and array.shape == layer.data.shape
        assert array.tobytes() == layer.data.tobytes()
        assert not np.shares_memory(array, layer.data)
    assert original.nearby((0, 0), 20, distances=True) == restored.nearby((0, 0), 20, distances=True)


@pytest.mark.parametrize("suffix", [".json", ".json.gz"])
@pytest.mark.parametrize("plugin_enabled", [False, True])
def test_post_reload_save_preserves_flags_prefab_overrides_and_exact_continuation(
    tmp_path, clean_components, suffix, plugin_enabled,
):
    directory, source, world, first, _ = build_plugin_world(tmp_path)
    original_values = {entity: payload.value for entity, payload in world.query(COMPONENT)}
    painted = world.layers["paint"].data
    paint_before = painted.copy()
    world.enable_module("plugin:pulse", plugin_enabled)
    source.write_text(plugin_source(2), encoding="utf-8")
    assert world.reload_plugin("pulse") == ["pulse", "disabled_probe"]
    assert world.layers["paint"].data is painted
    np.testing.assert_array_equal(painted, paint_before)
    assert world.layers["paint"].tooltip == "version 2"
    assert world.prefabs["actor"][COMPONENT]["value"] == 2
    for entity, payload in world.query(COMPONENT):
        assert payload.value == original_values[entity] and payload.boost == 3
        assert not hasattr(payload, "legacy")

    edited_prefab = {
        "Position": {"x": 0.25, "y": 2.25}, COMPONENT: {"value": 31, "boost": 4},
        "Appearance": {"color": [10, 20, 30]},
    }
    world.define_prefab("actor", edited_prefab)
    third = world.spawn_prefab("actor", entity_name="third", **{
        f"{COMPONENT}.value": 50, "Position.x": 3.5,
    })
    assert world.get(third, COMPONENT).value == 50
    assert world.prefabs["actor"] == edited_prefab
    world.run(2)
    saved = world.save(tmp_path / ("after_reload" + suffix))
    COMPONENTS.unregister(COMPONENT)
    restored = World.load(saved, plugins=[directory])
    assert restored.module_enabled("resources") is False
    assert restored.module_enabled("plugin:pulse") is plugin_enabled
    assert restored.scheduler.get("disabled_probe").enabled is False
    assert "disabled_probe_ran" not in restored.resources
    assert restored.prefabs["actor"] == edited_prefab
    assert restored.entity("first") == first and restored.entity("third") == third
    assert_exact_continuation_state(world, restored)

    # Saved allocator reuse and saved prefab edits affect subsequent spawns too.
    new_ids = [owner.spawn_prefab("actor", entity_name="after_load", **{
        f"{COMPONENT}.value": 42, "Position.y": 0.75,
    }) for owner in (world, restored)]
    assert new_ids[0] == new_ids[1]
    for steps in (1, 3, 6):
        world.run(steps)
        restored.run(steps)
        assert_exact_continuation_state(world, restored)


@pytest.mark.parametrize("suffix", [".json", ".json.gz"])
def test_failed_reload_keeps_running_data_and_restored_good_source_resumes_after_save(
    tmp_path, clean_components, suffix,
):
    directory, source, world, _, _ = build_plugin_world(tmp_path)
    before = deepcopy(world.to_dict())
    layer = world.layers["paint"]
    old_class = COMPONENTS.get(COMPONENT).cls
    # Prefab mutation is outside the registration transaction: keep that
    # declaration unchanged while replacing supported registrations and failing.
    source.write_text(
        plugin_source(2, prefab_value=1) + '\nraise RuntimeError("broken replacement")\n',
        encoding="utf-8",
    )
    with pytest.raises(PluginError, match="broken replacement"):
        world.reload_plugin("plugin:pulse")
    assert world.to_dict() == before
    assert world.layers["paint"] is layer
    assert COMPONENTS.get(COMPONENT).cls is old_class
    world.run(2)
    saved = world.save(tmp_path / ("after_failed_reload" + suffix))

    # The save contains no old Python source. A broken file still fails explicitly
    # on a fresh load; returning to the last good source recreates the old logic.
    with pytest.raises(SerializationError, match="broken replacement") as error:
        World.load(saved, plugins=[directory])
    assert isinstance(error.value.__cause__, PluginError)
    assert isinstance(error.value.__cause__.__cause__, RuntimeError)
    source.write_text(plugin_source(1), encoding="utf-8")
    restored = World.load(saved, plugins=[directory])
    assert_exact_continuation_state(world, restored)
    for steps in (1, 3, 6):
        world.run(steps)
        restored.run(steps)
        assert_exact_continuation_state(world, restored)


@pytest.mark.parametrize("explicit_directory", [False, True])
def test_unavailable_plugin_classes_raise_without_silently_dropping_saved_components(
    tmp_path, clean_components, explicit_directory,
):
    directory, source, world, first, second = build_plugin_world(tmp_path)
    saved = world.save(tmp_path / "missing_class.json")
    raw = saved.read_bytes()
    assert [row[0] for row in json.loads(raw)["components"][COMPONENT]] == [first, second]
    COMPONENTS.unregister(COMPONENT)
    if explicit_directory:
        source.write_text("# This code no longer supplies SaveReloadPayload.\n", encoding="utf-8")
    with pytest.raises(UnknownComponentError, match=r"plugins=\[directory\]") as error:
        World.load(saved, plugins=[directory] if explicit_directory else ())
    assert COMPONENT in str(error.value)
    assert saved.read_bytes() == raw


def test_v1_does_not_persist_edited_system_orders_for_continuation(tmp_path, clean_components):
    directory, source, world, _, _ = build_plugin_world(tmp_path)
    world.scheduler.get("pulse").order = -20
    source.write_text(plugin_source(2), encoding="utf-8")
    world.reload_plugin("pulse")
    assert world.scheduler.get("pulse").order == -20
    world.enable_module("resources")
    saved = world.save(tmp_path / "edited_order.json")
    assert "system_order" not in json.loads(saved.read_text(encoding="utf-8"))
    restored = World.load(saved, plugins=[directory])
    assert restored.scheduler.get("pulse").order == restored.scheduler.get("pulse").base_order == 5
    world.step()
    restored.step()
    assert world.rng.bit_generator.state == restored.rng.bit_generator.state
    assert world.layers["paint"].data.tobytes() != restored.layers["paint"].data.tobytes()
