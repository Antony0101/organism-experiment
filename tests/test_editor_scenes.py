from copy import deepcopy

import pytest

from simworld import BUILTIN_MODULES, World
from simworld.editor import SceneError


def test_new_world_defaults_and_detached_scene_envelope():
    from simworld.editor.scenes import new_world, scene_to_dict
    world = new_world(7, 3, seed=9)
    assert set(BUILTIN_MODULES) <= set(world.modules)
    assert world.terrains.get("land").color == (90, 140, 70)
    assert world.layers["terrain"].data.shape == (3, 7)
    metadata = {"camera": {"cx": 2}, "system_order": {"stale": 10}}
    scene = scene_to_dict(world, name="example", editor=metadata)
    assert list(scene) == ["format", "scene_version", "name", "editor", "schemas", "world"]
    assert scene["editor"]["system_order"] == {}
    metadata["camera"]["cx"] = 9
    assert scene["editor"]["camera"]["cx"] == 2
    empty = new_world(builtin=False, terrain=False)
    assert list(empty.modules) == ["core"] and not empty.layers


def test_plain_world_wrapping_and_only_explicit_incremental_migrations(monkeypatch):
    from simworld.editor.scenes import MIGRATIONS, migrate_scene, scene_to_dict
    world = World(7, 3)
    plain = world.to_dict()
    assert migrate_scene(plain)["world"] == plain
    scene = scene_to_dict(world)
    old = deepcopy(scene)
    old["scene_version"] = 0
    with pytest.raises(SceneError, match="migration"):
        migrate_scene(old)
    monkeypatch.setitem(MIGRATIONS, 0, lambda data: {**data, "scene_version": 1})
    assert migrate_scene(old) == scene and old["scene_version"] == 0
    monkeypatch.setitem(MIGRATIONS, 0, lambda data: {**data, "scene_version": 2})
    with pytest.raises(SceneError, match="advance"):
        migrate_scene(old)


@pytest.mark.parametrize("data", [None, {}, {"format": "wrong"}, {"format": "simworld-scene", "scene_version": 2}, {"format": "simworld-scene", "scene_version": True}, {"format": "simworld-scene", "scene_version": 1, "world": []}])
def test_malformed_or_newer_scene_envelopes_fail_clearly(data):
    from simworld.editor.scenes import migrate_scene
    with pytest.raises(SceneError):
        migrate_scene(data)


def test_scene_load_registers_schemas_first_and_preserves_order_rng_and_metadata(clean_components):
    from simworld.editor import ComponentSchema, FieldSchema, SchemaStore, store_order, world_fingerprint
    from simworld.editor.scenes import scene_from_dict, scene_to_dict
    from simworld.registry import COMPONENTS
    store, world = SchemaStore(), World(7, 3, seed=9)
    store.define(ComponentSchema("SceneData", [FieldSchema("value", "int", 4)]))
    cls = COMPONENTS.get("SceneData").cls
    world.spawn(cls(6))
    world.spawn(cls(8))
    world._systems["spatial_sync"].order = -90
    data = scene_to_dict(world, store, editor={"camera": {"cx": 3}})
    assert data["editor"]["system_order"] == {"spatial_sync": -90}
    COMPONENTS.unregister("SceneData")
    restored, metadata = scene_from_dict(data, SchemaStore())
    assert world_fingerprint(restored) == world_fingerprint(world)
    assert store_order(restored) == store_order(world) and metadata["camera"] == {"cx": 3}
    assert restored.scheduler.ordered()[0].name == "spatial_sync"


def test_scene_load_resolves_and_deduplicates_plugins_before_restoring_entities(tmp_path, clean_components):
    import json
    from simworld.editor.scenes import load_scene, scene_to_dict
    from simworld.registry import COMPONENTS
    plugins, scenes = tmp_path / "plugins", tmp_path / "scenes"
    plugins.mkdir(); scenes.mkdir()
    marker = tmp_path / "calls"
    (plugins / "example.py").write_text(
        'from simworld import component, system\n'
        '@component\nclass ScenePluginData:\n    value: int = 2\n'
        '@system\ndef plugin_update(world):\n    world.resources["called"] = True\n'
        f'def setup(world):\n    from pathlib import Path\n    with Path({str(marker)!r}).open("a") as f: f.write("x")\n')
    world = World(7, 3)
    world.load_plugins(plugins)
    world.spawn(COMPONENTS.get("ScenePluginData").cls(8))
    data = scene_to_dict(world, editor={"plugin_dirs": ["../plugins"]})
    path = scenes / "main.scene.json"
    path.write_text(json.dumps(data))
    COMPONENTS.unregister("ScenePluginData")
    marker.unlink()
    restored, metadata = load_scene(path, plugins=[plugins])
    assert marker.read_text() == "x" and restored.plugin_names() == ["plugin:example"]
    assert restored.get(restored.entities()[0], "ScenePluginData").value == 8
    restored.step()
    assert restored.resources["called"] is True


def test_failed_scene_load_rolls_back_schema_registrations(clean_components):
    from simworld.editor import ComponentSchema, SchemaStore
    from simworld.editor.scenes import scene_from_dict, scene_to_dict
    from simworld.registry import COMPONENTS
    store = SchemaStore()
    data = scene_to_dict(World())
    data["schemas"] = [ComponentSchema("Leaked").to_dict()]
    data["world"]["components"] = {"Position": "malformed rows"}
    registry = dict(COMPONENTS.items())
    with pytest.raises(SceneError):
        scene_from_dict(data, store)
    assert dict(COMPONENTS.items()) == registry and store.schemas == {}


@pytest.mark.parametrize("mode", ["embedded", "sidecar"])
def test_scene_layer_modes_preserve_dtype_values_order_and_metadata(tmp_path, mode):
    import json
    import numpy as np
    from simworld.editor import store_order, world_fingerprint
    from simworld.editor.scenes import load_scene, save_scene
    from tests.editor_helpers import build_demo
    world = build_demo()
    layer = world.define_layer("vector", dtype=">i2", default=2, shape=(2,))
    layer.data[1, 2] = (3, 4)
    path = tmp_path / "main.scene.json"
    save_scene(world, path, editor={"note": "test"}, layers=mode)
    restored, metadata = load_scene(path)
    assert world_fingerprint(restored) == world_fingerprint(world)
    assert store_order(restored) == store_order(world) and metadata["note"] == "test"
    assert restored.layers["vector"].data.dtype == np.dtype(">i2")
    data = json.loads(path.read_text())
    if mode == "sidecar":
        assert [l["array"]["key"] for l in data["world"]["layers"]] == ["layer0", "layer1", "layer2"]
        sidecar = tmp_path / "main.layers.npz"
        assert sidecar.exists()
        save_scene(world, path, layers="embedded")
        assert not sidecar.exists()


@pytest.mark.parametrize("damage", ["missing_file", "missing_key", "wrong_shape"])
def test_sidecar_errors_report_scene_error(tmp_path, damage):
    import numpy as np
    from simworld.editor.scenes import load_scene, save_scene
    world = World(7, 3)
    world.define_layer("heat")
    path = tmp_path / "main.scene.json"
    save_scene(world, path, layers="sidecar")
    sidecar = tmp_path / "main.layers.npz"
    if damage == "missing_file":
        sidecar.unlink()
    elif damage == "missing_key":
        np.savez_compressed(sidecar, wrong=np.zeros((3, 7)))
    else:
        np.savez_compressed(sidecar, layer0=np.zeros((7, 3)))
    with pytest.raises(SceneError):
        load_scene(path)


@pytest.mark.parametrize("mode", ["embedded", "sidecar"])
def test_gzip_scenes_load_and_record_scene_relative_plugin_locations(tmp_path, mode):
    import gzip, json
    from simworld.editor.scenes import load_scene, save_scene
    plugins, folder = tmp_path / "plugins", tmp_path / "scenes"
    plugins.mkdir()
    world = World(7, 3)
    world.load_plugins(plugins)
    world.define_layer("heat", default=4)
    path = folder / "main.scene.json.gz"
    save_scene(world, path, name="日本語", layers=mode)
    assert path.read_bytes()[:2] == b"\x1f\x8b"
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        data = json.load(stream)
    assert data["name"] == "日本語" and data["editor"]["plugin_dirs"] == ["../plugins"]
    restored, _ = load_scene(path)
    assert restored.layers["heat"].get(0, 0) == 4


@pytest.mark.parametrize("mode", ["embedded", "sidecar"])
def test_failed_scene_replace_preserves_previous_scene_and_sidecar(tmp_path, monkeypatch, mode):
    from simworld.editor import scenes
    world = World(7, 3)
    world.define_layer("heat", default=2)
    path = tmp_path / "main.scene.json"
    scenes.save_scene(world, path, layers="sidecar")
    sidecar = tmp_path / "main.layers.npz"
    before_scene, before_npz = path.read_bytes(), sidecar.read_bytes()
    world.layers["heat"].fill(9)
    world.resources['changed'] = True  # Force JSON replacement as well as NPZ.
    real_replace = scenes.os.replace
    def fail_final_scene(source, target):
        if scenes.Path(target) == path:
            raise OSError("simulated commit failure")
        return real_replace(source, target)
    monkeypatch.setattr(scenes.os, "replace", fail_final_scene)
    with pytest.raises(SceneError, match="commit failure"):
        scenes.save_scene(world, path, layers=mode)
    assert path.read_bytes() == before_scene and sidecar.read_bytes() == before_npz
    restored, _ = scenes.load_scene(path)
    assert restored.layers["heat"].get(0, 0) == 2
    assert not list(tmp_path.glob("*.tmp"))


def test_corrupt_sidecar_reports_scene_error_and_rolls_back_schemas(tmp_path, clean_components):
    from simworld.editor import ComponentSchema, SchemaStore
    from simworld.editor.scenes import load_scene, save_scene
    from simworld.registry import COMPONENTS
    world, store = World(7, 3), SchemaStore()
    store.define(ComponentSchema("ArchiveData"))
    world.define_layer("heat")
    path = tmp_path / "main.scene.json"
    save_scene(world, path, store, layers="sidecar")
    COMPONENTS.unregister("ArchiveData")
    sidecar = tmp_path / "main.layers.npz"
    content = sidecar.read_bytes()
    sidecar.write_bytes(content.replace(b"PK\x01\x02", b"BROK", 1))
    registry = dict(COMPONENTS.items())
    fresh = SchemaStore()
    with pytest.raises(SceneError):
        load_scene(path, fresh)
    assert dict(COMPONENTS.items()) == registry and not fresh.schemas


def test_scene_save_keeps_original_relative_plugin_location_after_chdir(tmp_path, monkeypatch):
    from simworld.editor.scenes import load_scene, save_scene
    a, b = tmp_path / "a", tmp_path / "b"
    (a / "plugins").mkdir(parents=True)
    b.mkdir()
    (a / "plugins" / "example.py").write_text('def setup(world):\n    world.resources["plugin_present"] = True\n')
    monkeypatch.chdir(a)
    world = World()
    world.load_plugins("plugins")
    monkeypatch.chdir(b)
    path = tmp_path / "main.scene.json"
    save_scene(world, path)
    restored, metadata = load_scene(path)
    assert restored.plugin_names() == ["plugin:example"]
    assert metadata["plugin_dirs"] == ["a/plugins"]
