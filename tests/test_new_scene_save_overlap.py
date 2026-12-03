"""A project-bound New must consume the schemas its preceding Save commits."""
import json
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
pytest.importorskip("PySide6")
from PySide6.QtCore import QSettings

from simworld import Position
from simworld.editor import ComponentSchema, EditorSession, FieldSchema
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.project import ProjectManager
from simworld.editor.scenes import RecentFiles


@pytest.mark.parametrize("example", [False, True], ids=["empty-world", "moving-agents"])
def test_new_after_save_keeps_just_saved_project_schemas_and_wizard_choices(
    tmp_path, clean_components, monkeypatch, example,
):
    project = ProjectManager.create(tmp_path / "project")
    session = EditorSession(recent=RecentFiles(tmp_path / "recent.json"))
    session.open_project(project.root)
    entity = session.create_entity(position=(1, 2))
    current_path = project.scene_path("main")
    session.save_scene(current_path)
    app = DesktopApp(session, settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    try:
        # This schema exists only in the current authored document until the
        # replacement workflow saves it. Its first candidate therefore cannot
        # obtain the new definition from the project's schema directory yet.
        app.call(session.define_schema, ComponentSchema(
            "JustSavedType", [FieldSchema("amount", "int", 3)]))
        app.call(session.add_component, entity, "JustSavedType")
        assert not (project.schemas_dir / "JustSavedType.json").exists()
        entities = app.open_window("Entities")
        row = entities.form.rows[f"entity.{entity}.Position.x"]
        row.input.setText("8.5")
        assert row.pending
        specification = {"width": 7, "height": 5, "seed": 37, "example": example}
        wizard_calls = []
        def choose_world():
            wizard_calls.append(dict(specification))
            return dict(specification)
        monkeypatch.setattr(app, "choose_new_world", choose_world)
        monkeypatch.setattr(app, "ask_unsaved", lambda: "save")
        draft_decisions = []
        def apply_drafts(drafts):
            draft_decisions.append(tuple(drafts))
            return "apply"
        monkeypatch.setattr(app, "ask_drafts", apply_drafts)

        assert app.document_action("new"), app.last_error
        assert wizard_calls == [specification] and len(draft_decisions) == 1
        saved = json.loads(current_path.read_text())
        positions = dict(saved["world"]["components"]["Position"])
        assert positions[entity]["x"] == 8.5
        assert any(schema["name"] == "JustSavedType" for schema in saved["schemas"])
        assert session.project.root == project.root and session.scene_path is None
        assert (session.world.width, session.world.height, session.world.settings.seed) == (7, 5, 37)
        assert session.world.count(Position) == (12 if example else 0)
        assert "JustSavedType" in session.schemas.schemas
        assert session.schemas.schemas["JustSavedType"].fields[0].default == 3
        schema_path = project.schemas_dir / "JustSavedType.json"
        saved_schema = schema_path.read_bytes()

        # A stale empty schema store would prune the just-saved project file
        # here. The new document must retain and embed that same definition.
        new_path = project.scene_path("next")
        assert app.document_action("save", new_path), app.last_error
        assert schema_path.read_bytes() == saved_schema
        assert any(schema["name"] == "JustSavedType"
                   for schema in json.loads(new_path.read_text())["schemas"])
        assert wizard_calls == [specification]
    finally:
        app.shutdown()
