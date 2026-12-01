import json

import pytest

from simworld.editor import ProjectError


def test_project_create_open_layout_names_metadata_and_no_overwrite(tmp_path):
    from simworld.editor.project import ProjectManager, is_project
    root = tmp_path / "example"
    project = ProjectManager.create(root, name="Example")
    assert project.name == "Example" and is_project(root)
    assert all((root / d).is_dir() for d in ("scenes", "prefabs", "plugins", "schemas"))
    assert project.scene_path("main") == root / "scenes" / "main.scene.json"
    assert project.main_scene_path() is None
    project.scene_path("second").write_text("{}")
    project.scene_path("first").write_text("{}")
    assert project.main_scene_path() == project.scene_path("first")
    project.meta["main_scene"] = "scenes/second.scene.json"
    project.save_meta()
    opened = ProjectManager.open(root)
    assert opened.meta == project.meta and opened.main_scene_path() == project.scene_path("second")
    before = (root / "project.json").read_bytes()
    with pytest.raises(ProjectError):
        ProjectManager.create(root)
    assert (root / "project.json").read_bytes() == before


@pytest.mark.parametrize("name", ["", ".hidden", "..", "../escape", "a/b", "a\\b", "/absolute", "C:drive", "bad\x00name"])
def test_scene_names_cannot_escape_project(tmp_path, name):
    from simworld.editor.project import ProjectManager
    project = ProjectManager.create(tmp_path / "project")
    with pytest.raises(ProjectError):
        project.scene_path(name)


@pytest.mark.parametrize("changes", [{"format": "wrong"}, {"project_version": 2}, {"project_version": True}, {"main_scene": "../outside.scene.json"}, {"main_scene": "/outside.scene.json"}])
def test_invalid_project_metadata_and_newer_versions_fail(tmp_path, changes):
    from simworld.editor.project import ProjectManager
    root = tmp_path / "project"
    project = ProjectManager.create(root)
    (root / "project.json").write_text(json.dumps({**project.meta, **changes}))
    with pytest.raises(ProjectError):
        ProjectManager.open(root)


def test_project_prefab_roundtrip_independence_scene_precedence_and_delete(tmp_path):
    from simworld import Position, World
    from simworld.components import Parent
    from simworld.editor import CommandStack, DefinePrefabFromEntity
    from simworld.editor.project import ProjectManager
    project, world = ProjectManager.create(tmp_path / "project"), World()
    entity = world.spawn(Position(2, 3), Parent(0))
    CommandStack().execute(world, DefinePrefabFromEntity(world, entity, "captured"))
    project.save_prefab("captured", world.prefabs["captured"])
    assert project.prefab_names() == ["captured"]
    spec = project.read_prefab("captured")
    assert spec == {"Position": {"x": 2, "y": 3}} and "Parent" not in spec
    spec["Position"]["x"] = 90
    assert project.read_prefab("captured")["Position"]["x"] == 2
    target = World()
    target.define_prefab("captured", {})
    project.save_prefab("extra", {"Position": {"x": 8}})
    assert project.load_prefabs(target) == ["extra"]
    assert target.prefabs["captured"] == {} and target.prefabs["extra"]["Position"]["x"] == 8
    project.delete_prefab_file("extra")
    assert project.prefab_names() == ["captured"]


def test_bad_project_prefabs_are_atomic_for_files_and_world(tmp_path):
    from simworld import World
    from simworld.editor.project import ProjectManager
    project = ProjectManager.create(tmp_path / "project")
    project.save_prefab("valid", {"Position": {"x": 2}})
    path = project.prefabs_dir / "valid.json"
    before = path.read_bytes()
    with pytest.raises(ProjectError):
        project.save_prefab("valid", {"Position": {"unknown": 2}})
    assert path.read_bytes() == before
    (project.prefabs_dir / "zbad.json").write_text('{"format":"wrong"}')
    world = World()
    with pytest.raises(ProjectError):
        project.load_prefabs(world)
    assert world.prefabs == {}
    with pytest.raises(ProjectError):
        project.save_prefab("../outside", {})


def test_invalid_utf8_project_name_does_not_strand_a_project_file(tmp_path):
    from simworld.editor.project import ProjectManager
    root = tmp_path / "project"
    with pytest.raises(ProjectError):
        ProjectManager.create(root, name="bad\ud800name")
    assert not (root / "project.json").exists()
    assert ProjectManager.create(root, name="valid").name == "valid"


def test_project_load_order_scene_precedence_and_first_save(tmp_path, clean_components):
    from simworld.editor.project import ProjectManager
    from simworld.editor.schema import SchemaStore, ComponentSchema, FieldSchema
    project = ProjectManager.create(tmp_path / "project")
    store = SchemaStore()
    store.define(ComponentSchema("Territory", [FieldSchema("strength", default=3)]))
    project.save_schemas(store)
    plugin = project.new_plugin_file("toxin", 'from simworld import component\n@component\nclass Toxin:\n    amount: float = 1.0\n')
    (project.plugins_dir / "_private.py").write_text("raise RuntimeError('private')")
    assert project.plugin_files() == [plugin]
    project.save_prefab("territory", {"Territory": {"strength": 7}})
    # Simulate a fresh schema store and registry before opening the project.
    store.remove("Territory")
    world = project.new_scene_world(store, 9, 5, 7)
    assert world.prefabs["territory"]["Territory"]["strength"] == 7
    assert world.plugin_names() == ["plugin:toxin"]
    project.save_prefab("poison", {"Toxin": {"amount": 2}})
    world.define_prefab("poison", {})
    path = project.save_scene(world, "main", store, layers="embedded", editor={})
    assert project.main_scene_path() == path
    restored, meta = project.load_scene("main", SchemaStore())
    assert restored.prefabs["poison"] == {} and json.loads(path.read_text())["name"] == "main"
    assert project.changed_plugins(restored) == []
    other, _ = project.load_scene(path, SchemaStore())
    assert other.width == 9 and other.height == 5


def test_plugin_reload_uses_mtime_inequality_and_fresh_same_size_source(tmp_path):
    import os
    from simworld import World
    from simworld.errors import PluginError
    from simworld.editor.project import ProjectManager
    project = ProjectManager.create(tmp_path / "project")
    source = 'from simworld import system\n@system\ndef probe(w):\n    w.resources["probe"] = 1\n'
    path = project.new_plugin_file("probe.py", source)
    world = World()
    project.load_plugins(world)
    stamp = path.stat().st_mtime_ns
    path.write_text(source.replace("= 1", "= 2"))
    os.utime(path, ns=(stamp - 1000000000, stamp - 1000000000))
    assert project.changed_plugins(world) == ["plugin:probe"]
    project.reload_plugin(world, "probe")
    world.step()
    assert world.resources["probe"] == 2
    assert project.changed_plugins(world) == []
    with pytest.raises(ProjectError):
        project.new_plugin_file("probe", "bad replacement")
    assert path.read_text() == source.replace("= 1", "= 2")
    path.write_text("invalid syntax !")
    os.utime(path, ns=(stamp, stamp))
    with pytest.raises(PluginError):
        project.reload_plugin(world, "probe")
    assert project.changed_plugins(world) == ["plugin:probe"]


def test_default_plugin_template_is_loadable_and_names_are_safe(tmp_path):
    from simworld import World
    from simworld.editor.project import ProjectManager
    project = ProjectManager.create(tmp_path / "project")
    project.new_plugin_file("wind")
    project.load_plugins(World())
    for name in ("../escape", "_hidden", "bad-name", "x.txt"):
        with pytest.raises(ProjectError):
            project.new_plugin_file(name)


def test_project_relative_scene_paths_and_compressed_scene_names(tmp_path):
    from pathlib import Path
    from simworld import World
    from simworld.editor.project import ProjectManager
    from simworld.editor.schema import SchemaStore
    import gzip
    project = ProjectManager.create(tmp_path / "project")
    path = project.save_scene(World(3, 2), "main.scene.json.gz", SchemaStore())
    with gzip.open(path, "rt") as stream:
        assert json.load(stream)["name"] == "main"
    restored, _ = project.load_scene(Path("scenes/main.scene.json.gz"), SchemaStore())
    assert restored.width == 3
