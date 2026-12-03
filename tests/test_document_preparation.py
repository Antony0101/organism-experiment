"""Scene/project validation must finish before replacing an active document."""

from copy import deepcopy
import json

import pytest

from simworld import COMPONENTS, Position, SimWorldError, World
from simworld.brains import BRAINS, BRAIN_FUNCTIONS
from simworld.modules import MODULES
from simworld.editor import ComponentSchema, EditorSession, FieldSchema, SchemaStore
from simworld.editor.documents import prepare_scene
from simworld.editor.project import ProjectManager
from simworld.editor.scenes import save_scene, scene_to_dict
from simworld.editor.state import store_order, world_fingerprint


def document_state(session):
    return {
        "world": session.world, "fingerprint": world_fingerprint(session.world),
        "store_order": store_order(session.world), "mode": session.mode,
        "snapshot": session._snapshot, "history": session.history.token,
        "selection": list(session.selection), "identity": session.document_id,
        "path": session.scene_path, "project": session.project,
        "schemas": session.schemas.to_list(), "metadata": deepcopy(session.editor_meta()),
        "dirty": session.dirty,
        "registries": [dict(registry.items()) for registry in
                       (COMPONENTS, BRAINS, BRAIN_FUNCTIONS, MODULES)],
    }


def assert_document_unchanged(session, expected):
    assert session.world is expected["world"]
    assert session._snapshot is expected["snapshot"]
    assert document_state(session) == expected


def bad_scene(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = scene_to_dict(World(2, 2))
    data["schemas"] = [ComponentSchema("FailedOpenSchema", [FieldSchema("value", "int", 4)]).to_dict()]
    data["world"]["components"] = {"Position": "malformed component rows"}
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.parametrize("entry_point", ["scene", "project"])
@pytest.mark.parametrize("mode", ["edit", "play", "paused"])
def test_failed_open_preserves_preview_history_selection_and_registrations(
        tmp_path, clean_components, entry_point, mode):
    session = EditorSession(World(4, 3, seed=71))
    entity = session.create_entity(position=(1, 1))
    session.set_field(entity, Position, "x", 2)
    session.set_field(entity, Position, "y", 2)
    session.undo()
    if mode != "edit":
        session.play()
        session.world.resources["preview_only"] = 9
        if mode == "paused":
            session.pause()
    if entry_point == "project":
        project = ProjectManager.create(tmp_path / "invalid project")
        bad_scene(project.scene_path("invalid"))
        project.meta["main_scene"] = "scenes/invalid.scene.json"
        project.save_meta()
        method, target = session.open_project, project.root
    else:
        method, target = session.open_scene, bad_scene(tmp_path / "invalid.scene.json")
    before = document_state(session)

    with pytest.raises(SimWorldError):
        method(target)

    assert_document_unchanged(session, before)
    assert session.history.can_redo
    assert "FailedOpenSchema" not in COMPONENTS


def test_preparing_valid_scene_is_detached_until_explicit_adoption(tmp_path, clean_components):
    schemas = SchemaStore()
    schemas.define(ComponentSchema("PreparedSceneData", [FieldSchema("value", "int", 3)]))
    source = World(3, 2, seed=12)
    source.define_layer("paint", dtype="int16", default=2)
    source.layers["paint"].data[0, 1] = 7
    entity = source.spawn(COMPONENTS.get("PreparedSceneData").cls(8), name="prepared")
    path = save_scene(source, tmp_path / "candidate.scene.json", schemas, layers="sidecar")
    COMPONENTS.unregister("PreparedSceneData")
    session = EditorSession(World(6, 5))
    session.create_entity()
    session.play()
    session.world.resources["live_preview"] = 17
    before = document_state(session)

    candidate = prepare_scene(session, path)

    assert_document_unchanged(session, before)
    assert "PreparedSceneData" not in COMPONENTS
    assert candidate.world is not source and candidate.world is not session.world
    adopted = candidate.adopt(session)
    assert adopted is session.world and session.mode == "edit" and session._snapshot is None
    assert session.scene_path == path and not session.dirty
    assert session.world.entity("prepared") == entity
    assert session.world.get(entity, "PreparedSceneData").value == 8
    assert session.world.layers["paint"].get(1, 0) == 7
    assert not session.history.can_undo and not session.history.can_redo

