"""Saved plugin paths stay data until directories are explicitly supplied."""

from copy import deepcopy
import textwrap

import pytest

from simworld import COMPONENTS, SerializationError, UnknownComponentError, World
from simworld.serialization import load_world, world_from_dict


def saved_plugin_world(tmp_path):
    directory = tmp_path / "plugins"
    directory.mkdir()
    marker = tmp_path / "setup_calls"
    source = directory / "toxin.py"
    source.write_text(textwrap.dedent(f'''
        from pathlib import Path
        from simworld import component, define_layer, define_prefab, system
        @component
        class PersistenceToxin:
            amount: int = 1
        define_layer("paint", default=1)
        define_prefab("victim", {{"PersistenceToxin": {{"amount": 8}}}})
        @system
        def apply_toxin(world):
            for entity, toxin in world.query("PersistenceToxin"):
                toxin.amount += 1
        def setup(world):
            with Path({str(marker)!r}).open("a", encoding="utf-8") as stream:
                stream.write(str(world.count()) + "\\n")
            world.rng.uniform(size=11)
    '''), encoding="utf-8")
    world = World(3, 2, seed=41)
    world.load_plugins(directory)
    entity = world.spawn_prefab("victim")
    world.set_name(entity, "victim")
    world.layers["paint"].data[0, 1] = 7
    world.rng.uniform(size=5)
    data = world.to_dict()
    marker.unlink()
    return directory, marker, world, entity, data


def test_registered_plugin_data_loads_without_executing_saved_paths_or_installing_systems(
    tmp_path, clean_components,
):
    directory, marker, original, entity, data = saved_plugin_world(tmp_path)
    before = deepcopy(data)
    assert data["modules"] == [{
        "name": "plugin:toxin", "options": {"file": str((directory / "toxin.py").resolve())},
        "enabled": True,
    }]

    restored = World.from_dict(data)
    assert not marker.exists()
    assert restored.plugin_names() == []
    assert "apply_toxin" not in restored.scheduler.systems
    assert restored.entity("victim") == entity
    assert restored.get(entity, "PersistenceToxin").amount == 8
    assert restored.layers["paint"].get(1, 0) == 7
    assert restored.rng.bit_generator.state == original.rng.bit_generator.state
    restored.step()
    assert restored.get(entity, "PersistenceToxin").amount == 8
    assert data == before


def test_missing_plugin_component_reports_explicit_loading_hint_without_executing_source(
    tmp_path, clean_components,
):
    _, marker, _, _, data = saved_plugin_world(tmp_path)
    before = deepcopy(data)
    COMPONENTS.unregister("PersistenceToxin")

    with pytest.raises(UnknownComponentError, match=r"plugins=\[directory\]") as error:
        world_from_dict(data)
    assert "PersistenceToxin" in str(error.value)
    assert not marker.exists()
    assert "PersistenceToxin" not in COMPONENTS
    assert data == before


@pytest.mark.parametrize("entry_point", ["dictionary", "world_dictionary", "json", "gzip"])
def test_explicit_directories_register_components_before_restoration_and_preserve_saved_rng(
    tmp_path, clean_components, entry_point,
):
    directory, marker, original, entity, data = saved_plugin_world(tmp_path)
    before = deepcopy(data)
    if entry_point in ("json", "gzip"):
        suffix = ".json.gz" if entry_point == "gzip" else ".json"
        path = original.save(tmp_path / ("world" + suffix))
    COMPONENTS.unregister("PersistenceToxin")

    if entry_point == "dictionary":
        restored = world_from_dict(data, plugins=[directory])
    elif entry_point == "world_dictionary":
        restored = World.from_dict(data, plugins=[directory])
    elif entry_point == "json":
        restored = load_world(path, plugins=[directory])
    else:
        restored = World.load(path, plugins=[directory])

    assert marker.read_text(encoding="utf-8") == "0\n"
    assert restored.plugin_names() == ["plugin:toxin"]
    assert restored.plugin_dirs == [str(directory)]
    assert type(restored.get(entity, "PersistenceToxin")) is COMPONENTS.get("PersistenceToxin").cls
    assert restored.get(entity, "PersistenceToxin").amount == 8
    assert restored.entity("victim") == entity
    assert restored.layers["paint"].get(1, 0) == 7
    assert restored.to_dict() == data
    assert data == before
    assert restored.rng.uniform(size=6).tolist() == original.rng.uniform(size=6).tolist()
    restored.step()
    assert restored.get(entity, "PersistenceToxin").amount == 9


def test_explicit_directories_accept_a_generator_and_never_follow_saved_file_options(
    tmp_path, clean_components,
):
    directory, marker, _, entity, data = saved_plugin_world(tmp_path)
    forbidden_marker = tmp_path / "saved_path_executed"
    forbidden_source = tmp_path / "saved_path.py"
    forbidden_source.write_text(
        f"from pathlib import Path\nPath({str(forbidden_marker)!r}).touch()\n",
        encoding="utf-8",
    )
    data["modules"][0]["options"]["file"] = str(forbidden_source)
    before = deepcopy(data)
    COMPONENTS.unregister("PersistenceToxin")

    restored = world_from_dict(data, plugins=(entry for entry in [directory]))
    assert marker.read_text(encoding="utf-8") == "0\n"
    assert not forbidden_marker.exists()
    assert restored.get(entity, "PersistenceToxin").amount == 8
    assert restored.module_options("plugin:toxin")["file"] == str((directory / "toxin.py").resolve())
    assert data == before


@pytest.mark.parametrize("kind", ["string", "path"])
def test_single_plugin_directory_requires_an_explicit_directory_collection(tmp_path, kind):
    directory = str(tmp_path) if kind == "string" else tmp_path
    with pytest.raises(SerializationError, match=r"plugins=\[directory\]"):
        world_from_dict(World().to_dict(), plugins=directory)
