"""Scene plugin lookup follows moved project/tree locations, not saved source paths."""

import gzip
import json
import shutil

import pytest

from simworld import COMPONENTS, World
from simworld.editor import EditorSession
from simworld.editor.project import ProjectManager
from simworld.editor.scenes import SCENE_VERSION, scene_to_dict

COMPONENT = "PortableSceneCounter"
PLUGIN = "plugin:portable_counter"


def _plugin_source(increment=2):
    return (
        "from simworld import component, system\n"
        "@component\n"
        f"class {COMPONENT}:\n"
        "    value: int = 0\n"
        "@system(stage='update', order=43)\n"
        "def portable_counter_update(world):\n"
        f"    for entity, counter in world.query('{COMPONENT}'):\n"
        f"        counter.value += {increment}\n")


def _read_scene(path):
    payload = path.read_bytes()
    return json.loads(gzip.decompress(payload) if path.suffix == ".gz" else payload)


def _project_with_plugin(root):
    project = ProjectManager.create(root, name="Portable simulation")
    plugin = project.plugins_dir / "portable_counter.py"
    plugin.write_text(_plugin_source(), encoding="utf-8")
    session = EditorSession(World(2, 2))
    session.open_project(root)
    entity = session.create_entity({COMPONENT: {"value": 7}}, name="portable agent")
    return session, plugin, entity


def test_scene_envelope_omits_only_redundant_file_metadata_and_keeps_engine_contract(
        tmp_path, clean_components):
    session, plugin, _ = _project_with_plugin(tmp_path / "project")
    session.world.module_options(PLUGIN)["threshold"] = 9

    scene = scene_to_dict(session.world)
    scene_plugin = next(module for module in scene["world"]["modules"] if module["name"] == PLUGIN)
    raw_plugin = next(module for module in session.world.to_dict()["modules"] if module["name"] == PLUGIN)

    assert scene["scene_version"] == SCENE_VERSION == 1
    assert scene_plugin["options"] == {"threshold": 9}
    assert raw_plugin["options"] == {"file": str(plugin.resolve()), "threshold": 9}
    assert session.world.module_options(PLUGIN)["file"] == str(plugin.resolve())


@pytest.mark.parametrize("layers,suffix", [
    ("embedded", ".scene.json"), ("sidecar", ".scene.json.gz"),
])
def test_saved_project_moves_without_original_path_and_reloads_moved_source(
        tmp_path, clean_components, layers, suffix):
    original_root = tmp_path / "original project"
    original, plugin, entity = _project_with_plugin(original_root)
    scene = original.project.scene_path("authored" + suffix)
    original.world.define_layer("paint", default=4)
    original.world.layers["paint"].data[0, 1] = 8
    original.save_scene(scene, layers=layers)
    data = _read_scene(scene)
    plugin_data = next(module for module in data["world"]["modules"] if module["name"] == PLUGIN)
    assert "file" not in plugin_data["options"]
    assert data["editor"]["plugin_dirs"] == ["../plugins"]
    assert str(original_root) not in json.dumps(data)
    assert original.world.module_options(PLUGIN)["file"] == str(plugin)
    relative_scene = scene.relative_to(original_root)
    moved_root = tmp_path / "moved project"
    shutil.move(str(original_root), str(moved_root))
    assert not original_root.exists()
    COMPONENTS.unregister(COMPONENT)

    reopened = EditorSession(World(1, 1))
    reopened.open_project(moved_root)

    moved_plugin = moved_root / "plugins" / "portable_counter.py"
    assert reopened.scene_path == moved_root / relative_scene
    assert reopened.world.entity("portable agent") == entity
    assert reopened.world.get(entity, COMPONENT).value == 7
    assert reopened.world.layers["paint"].get(1, 0) == 8
    assert reopened.world.module_options(PLUGIN)["file"] == str(moved_plugin)
    reopened.world.step()
    assert reopened.world.get(entity, COMPONENT).value == 9
    moved_plugin.write_text(_plugin_source(increment=5), encoding="utf-8")
    assert reopened.reload_plugin(PLUGIN) is not None
    reopened.world.step()
    assert reopened.world.get(entity, COMPONENT).value == 14
    assert reopened.project.changed_plugins(reopened.world) == []
    assert not original_root.exists()


def test_legacy_absolute_plugin_file_is_ignored_when_moved_project_reopens(
        tmp_path, clean_components):
    original_root = tmp_path / "legacy project"
    original, _, entity = _project_with_plugin(original_root)
    scene = original.project.scene_path("legacy")
    original.save_scene(scene)
    marker = tmp_path / "saved-file-path-was-executed"
    forbidden = tmp_path / "forbidden_saved_source.py"
    forbidden.write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).touch()\n"
        "raise RuntimeError('saved file metadata must never execute')\n",
        encoding="utf-8")
    data = _read_scene(scene)
    entry = next(module for module in data["world"]["modules"] if module["name"] == PLUGIN)
    entry["options"]["file"] = str(forbidden.resolve())
    scene.write_text(json.dumps(data), encoding="utf-8")
    moved_root = tmp_path / "moved legacy project"
    shutil.move(str(original_root), str(moved_root))
    COMPONENTS.unregister(COMPONENT)

    reopened = EditorSession(World(1, 1))
    reopened.open_project(moved_root)
    reopened.world.step()

    assert not marker.exists()
    assert reopened.world.get(entity, COMPONENT).value == 9
    assert reopened.world.module_options(PLUGIN)["file"] == str(moved_root / "plugins" / "portable_counter.py")
    assert reopened.scene_path == moved_root / "scenes" / "legacy.scene.json"
    assert not original_root.exists()


def test_standalone_scene_and_relative_plugin_tree_move_together(
        tmp_path, clean_components, monkeypatch):
    bundle = tmp_path / "standalone bundle"
    plugins = bundle / "plugins"
    plugins.mkdir(parents=True)
    (plugins / "portable_counter.py").write_text(_plugin_source(), encoding="utf-8")
    original = EditorSession(World(3, 2))
    original.world.load_plugins(plugins)
    entity = original.create_entity({COMPONENT: {"value": 11}})
    scene = bundle / "scenes" / "standalone.scene.json"
    original.save_scene(scene)
    assert _read_scene(scene)["editor"]["plugin_dirs"] == ["../plugins"]
    moved = tmp_path / "moved standalone bundle"
    shutil.move(str(bundle), str(moved))
    COMPONENTS.unregister(COMPONENT)
    unrelated_working_folder = tmp_path / "unrelated cwd"
    unrelated_working_folder.mkdir()
    monkeypatch.chdir(unrelated_working_folder)

    reopened = EditorSession(World(1, 1))
    reopened.open_scene(moved / "scenes" / "standalone.scene.json")
    reopened.world.step()

    assert reopened.project is None
    assert reopened.world.get(entity, COMPONENT).value == 13
    assert reopened.world.plugin_dirs == [str(moved / "plugins")]
    assert reopened.world.module_options(PLUGIN)["file"] == str(moved / "plugins" / "portable_counter.py")
    assert not bundle.exists()

