import json
from pathlib import Path

import pytest

from simworld import World, Position
from simworld.editor import EditorSession, Overlay, SceneError, EditorModeError
from simworld.editor.scenes import RecentFiles
from tests.editor_helpers import state


@pytest.fixture
def session(tmp_path):
    world = World(12, 8)
    world.define_layer("heat", default=0)
    return EditorSession(world, recent=RecentFiles(tmp_path / "recent.json"))


def test_session_save_open_editor_state_clean_tokens_and_merge_boundary(session, tmp_path):
    s = session
    entity = s.create_entity(position=(2, 3), name="Agent")
    s.set_active_layer("heat", .7)
    s.brush.radius = 2
    s.viewport.camera.cx, s.viewport.camera.cy, s.viewport.camera.zoom = 4, 6, 17
    s.viewport.settings.overlays["heat"] = Overlay("heat", ramp="coolwarm", opacity=.4, vmin=0, vmax=2)
    path = tmp_path / "scene.scene.json.gz"
    saved_state = state(s.world)
    assert s.save_scene(path, layers="sidecar") == path.resolve()
    assert not s.dirty and s.scene_path == path.resolve() and s.scene_name == "scene"
    s.set_field(entity, Position, "x", 9)
    s.undo()
    assert not s.dirty and state(s.world) == saved_state
    s.set_field(entity, Position, "x", 5)
    s.save_scene()
    s.set_field(entity, Position, "x", 6)
    s.undo()
    assert not s.dirty and s.world.get(entity, Position).x == 5
    s.new_scene(3, 2, seed=4)
    assert s.scene_path is None and not s.history.can_undo and s.selection == []
    s.open_scene(path)
    assert s.world.get(entity, Position).x == 5
    assert (s.viewport.camera.cx, s.viewport.camera.cy, s.viewport.camera.zoom) == (4, 6, 17)
    assert s.brush.radius == 2 and s.active_layer == "heat"
    assert s.viewport.settings.overlays["heat"].ramp == "coolwarm"
    assert not s.dirty and not s.history.can_undo and s.selection == []
    assert s.recent.paths[0] == str(path.resolve()) and s.layers_mode == "sidecar"


def test_failed_scene_open_or_save_leaves_current_state_and_registration(session, tmp_path, clean_components, monkeypatch):
    from simworld.registry import COMPONENTS
    from simworld.editor.schema import ComponentSchema
    s = session
    s.create_entity()
    before, token, world = state(s.world), s.history.token, s.world
    s.define_terrain("land", 0)
    before, token = state(s.world), s.history.token
    s.schemas.define(ComponentSchema("HeldSchema"))
    registry, schemas = dict(COMPONENTS.items()), s.schemas.to_list()
    malformed = tmp_path / "bad.scene.json"
    malformed.write_text('{"format":"simworld-scene","scene_version":999}')
    with pytest.raises(SceneError):
        s.open_scene(malformed)
    assert s.world is world and state(s.world) == before and s.history.token == token
    assert dict(COMPONENTS.items()) == registry and s.schemas.to_list() == schemas
    from simworld.editor import scenes
    data = scenes.scene_to_dict(World(), editor={"camera": {"zoom": 0}})
    data["schemas"] = [ComponentSchema("OpenedOnly").to_dict()]
    malformed.write_text(json.dumps(data))
    with pytest.raises(SceneError):
        s.open_scene(malformed)
    assert s.world is world and state(world) == before and s.history.token == token
    assert dict(COMPONENTS.items()) == registry and s.schemas.to_list() == schemas
    data["editor"] = {"camera": {"cx": 10 ** 1000}}
    malformed.write_text(json.dumps(data))
    with pytest.raises(SceneError):
        s.open_scene(malformed)
    assert s.world is world and dict(COMPONENTS.items()) == registry
    def fail(*args, **kw):
        raise SceneError("disk failure")
    monkeypatch.setattr(scenes, "save_scene", fail)
    with pytest.raises(SceneError):
        s.save_scene(tmp_path / "failed.scene.json")
    assert s.scene_path is None and s.dirty and not s.recent.paths
    assert s.history.token == token
    assert s.log.error_count >= 2


def test_open_stops_play_but_saving_requires_edit(session, tmp_path):
    s = session
    path = s.save_scene(tmp_path / "original.scene.json")
    s.play()
    s.advance(.1)
    with pytest.raises(EditorModeError):
        s.save_scene()
    s.open_scene(path)
    assert s.mode == "edit" and s.world.tick == 0 and s._snapshot is None


def test_session_project_creation_schema_save_first_main_and_prefab_precedence(session, tmp_path, clean_components):
    from simworld.editor.schema import ComponentSchema, FieldSchema
    from simworld.editor.project import ProjectManager
    s = session
    project = s.new_project(tmp_path / "project", name="Habitat")
    s.schemas.define(ComponentSchema("Territory", [FieldSchema("strength", default=4)]))
    entity = s.create_entity({"Territory": {}}, name="Agent")
    s.define_prefab_from_selection("agent")
    s.save_prefab_to_project("agent")
    path = s.save_scene(project.scene_path("main"))
    assert ProjectManager.open(project.root).main_scene_path() == path
    assert (project.schemas_dir / "Territory.json").exists() and not s.dirty
    # Project templates are fallback definitions; saved scene wins.
    project.save_prefab("agent", {"Position": {"x": 99}})
    s.new_scene(4, 3, seed=1)
    assert "Territory" in s.schemas.schemas and s.project is project
    s.open_project(project.root)
    assert s.world.get(entity, "Territory").strength == 4
    assert s.world.prefabs["agent"]["Territory"]["strength"] == 4
    assert s.project.name == "Habitat" and s.title == "main - Habitat"
    assert s.scene_path == path and not s.history.can_undo and not s.dirty
    s.open_scene(path)
    assert s.project.root == project.root and "Territory" in s.schemas.schemas


def test_failed_project_open_keeps_old_session_and_registry(session, tmp_path, clean_components):
    from simworld.editor.project import ProjectManager
    from simworld.editor.schema import ComponentSchema
    from simworld.registry import COMPONENTS
    from simworld.editor import ProjectError
    s = session
    s.create_entity()
    before, registry, world, token = state(s.world), dict(COMPONENTS.items()), s.world, s.history.token
    project = ProjectManager.create(tmp_path / "broken")
    (project.schemas_dir / "NewSchema.json").write_text(ComponentSchema("NewSchema").to_json())
    (project.prefabs_dir / "bad.json").write_text('{}')
    with pytest.raises(ProjectError):
        s.open_project(project.root)
    assert s.world is world and state(world) == before and s.project is None
    assert dict(COMPONENTS.items()) == registry and s.history.token == token
    assert not s.schemas.schemas and s.log.error_count == 1


def test_editor_metadata_uses_blueprint_layer_name_list_and_full_overlay_options(session):
    s = session
    s.viewport.settings.overlays["heat"] = Overlay("heat", ramp="heat", opacity=.3)
    meta = s.editor_meta()
    assert meta["overlays"] == ["heat"]
    assert meta["overlay_settings"]["heat"]["opacity"] == .3
    s._apply_meta({"overlays": ["heat"]})
    assert s.viewport.settings.overlays["heat"].ramp == "viridis"
    s._apply_meta(meta)
    assert s.viewport.settings.overlays["heat"].ramp == "heat"
