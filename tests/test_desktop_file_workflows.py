"""Picker and replacement workflows share the desktop document guard."""

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import json
from pathlib import Path

import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QFileDialog, QInputDialog

from simworld import Brain, Position, World
from simworld.editor import ComponentSchema, EditorSession, FieldSchema
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.project import ProjectManager
from simworld.editor.scenes import save_scene
from tests.test_document_preparation import assert_document_unchanged, bad_scene, document_state


@pytest.fixture
def desktop(tmp_path):
    app = DesktopApp(EditorSession(World(5, 4, seed=11)),
                     settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    yield app
    app.shutdown()


@pytest.mark.parametrize("save", [False, True])
def test_native_scene_picker_selection_and_cancel_have_usable_filters(desktop, monkeypatch, tmp_path, save):
    chosen = str(tmp_path / ("chosen.scene.json" if save else "existing.scene.json.gz"))
    calls = []
    def picker(*args, **kwargs):
        calls.append((args, kwargs))
        return chosen, ""
    method = "getSaveFileName" if save else "getOpenFileName"
    monkeypatch.setattr(QFileDialog, method, picker)
    before = document_state(desktop.session)
    assert desktop.choose_scene(save=save) == chosen
    args, kwargs = calls[-1]
    assert args[0] is desktop.main and "scene" in args[1].lower()
    assert "*.json" in args[3] and ".gz" in args[3]
    monkeypatch.setattr(QFileDialog, method, lambda *args, **kwargs: ("", ""))
    assert desktop.choose_scene(save=save) == ""
    assert_document_unchanged(desktop.session, before)


def test_native_project_picker_uses_directory_selection_and_cancel(desktop, monkeypatch, tmp_path):
    calls = []
    path = str(tmp_path / "project folder")
    def picker(*args, **kwargs):
        calls.append((args, kwargs))
        return path
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", picker)
    before = document_state(desktop.session)
    assert desktop.choose_project() == path
    assert calls[0][0][0] is desktop.main and "project" in calls[0][0][1].lower()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args, **kwargs: "")
    assert desktop.choose_project() == ""
    assert_document_unchanged(desktop.session, before)


@pytest.mark.parametrize("suffix", ["", ".scene.json", ".scene.json.gz", ".json", ".json.gz"])
def test_save_as_picker_adds_missing_suffix_and_preserves_supported_extensions(
        desktop, monkeypatch, tmp_path, suffix):
    chosen = str(tmp_path / ("authored" + suffix))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: (chosen, ""))
    desktop.call(desktop.session.create_entity)

    assert desktop.document_action("save_as")

    expected = tmp_path / ("authored" + (suffix or ".scene.json"))
    assert expected.is_file() and desktop.session.scene_path == expected
    assert not desktop.session.dirty


@pytest.mark.parametrize("operation,picker", [
    ("open", "choose_scene"), ("open_project", "choose_project"),
    ("open_path", "choose_scene_path"), ("open_project_path", "choose_project_path"),
    ("save_as_path", "choose_scene_path"),
])
def test_picker_cancel_does_not_resolve_or_drop_drafts(desktop, monkeypatch, operation, picker):
    entity = desktop.call(desktop.session.create_entity)
    row = desktop.open_window("Entities").form.rows[f"entity.{entity}.Position.x"]
    row.input.setText("4")
    before = document_state(desktop.session)
    monkeypatch.setattr(desktop, picker, lambda **kwargs: "")
    def unexpected_decision():
        raise AssertionError("Canceling a path selector must precede draft resolution.")
    monkeypatch.setattr(desktop, "ask_unsaved", unexpected_decision)

    assert not desktop.document_action(operation)

    assert row.pending and row.input.text() == "4"
    assert_document_unchanged(desktop.session, before)
    assert desktop._modal_depth == 0


@pytest.mark.parametrize("entry_point", ["scene", "project"])
@pytest.mark.parametrize("mode", ["edit", "play", "paused"])
def test_failed_desktop_open_preserves_drafts_and_live_document(
        desktop, monkeypatch, tmp_path, clean_components, entry_point, mode):
    session = desktop.session
    entity = desktop.call(session.create_entity, position=(1, 1))
    row = desktop.open_window("Entities").form.rows[f"entity.{entity}.Position.x"]
    row.input.setText("3.5")
    if mode != "edit":
        # Session callers may leave view drafts pending; even then a failed
        # replacement must not discard them or rewind the live preview.
        desktop.controller.perform(session.play)
        session.world.resources["preview_live"] = 23
        if mode == "paused":
            desktop.controller.perform(session.pause)
    if entry_point == "project":
        project = ProjectManager.create(tmp_path / "invalid project")
        bad_scene(project.scene_path("invalid"))
        project.meta["main_scene"] = "scenes/invalid.scene.json"
        project.save_meta()
        operation, path = "open_project", project.root
    else:
        operation, path = "open", bad_scene(tmp_path / "invalid.scene.json")
    monkeypatch.setattr(desktop, "ask_unsaved", lambda: "discard")
    monkeypatch.setattr(desktop, "ask_drafts", lambda drafts: "discard")
    before = document_state(session)

    assert not desktop.document_action(operation, path)

    assert desktop.last_error
    assert_document_unchanged(session, before)
    assert row.pending and row.input.text() == "3.5"
    assert desktop._modal_depth == 0 and not desktop._closed


def test_typed_path_fallbacks_open_scene_project_and_save_as(desktop, monkeypatch, tmp_path):
    candidate = World(3, 2)
    candidate.resources["source"] = "typed scene"
    scene = save_scene(candidate, tmp_path / "typed.scene.json")
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("  " + str(scene) + "  ", True))
    assert desktop.document_action("open_path")
    assert desktop.session.world.resources["source"] == "typed scene"
    project = ProjectManager.create(tmp_path / "typed project", name="Typed project")
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("  " + str(project.root) + "  ", True))
    assert desktop.document_action("open_project_path")
    assert desktop.session.project.root == project.root
    desktop.call(desktop.session.create_entity)
    target = tmp_path / "typed-save"
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("  " + str(target) + "  ", True))
    assert desktop.document_action("save_as_path")
    assert desktop.session.scene_path == target.with_suffix(".scene.json")
    assert desktop.session.scene_path.exists() and not desktop.session.dirty


def test_real_typed_path_dialog_can_cancel_without_argument_type_errors(desktop):
    """Exercise the actual Qt overload rather than concealing it with a stub."""
    def reject_input():
        for widget in desktop.qt.topLevelWidgets():
            if isinstance(widget, QInputDialog):
                widget.reject()
    before = document_state(desktop.session)
    for chooser in (desktop.choose_scene_path, desktop.choose_project_path):
        QTimer.singleShot(0, reject_input)
        assert chooser() == ""
    assert_document_unchanged(desktop.session, before)


@pytest.mark.parametrize("operation", ["scene", "project", "first_project_save"])
def test_save_before_open_same_document_keeps_applied_drafts_and_schemas(
        desktop, monkeypatch, tmp_path, clean_components, operation):
    """Preparing old disk data must not undo the save chosen by the user."""
    app, session = desktop, desktop.session
    marker = tmp_path / "plugin-executions.txt"
    if operation == "scene":
        plugins = tmp_path / "plugins"
        plugins.mkdir()
        target = tmp_path / "authored.scene.json"
    else:
        project = ProjectManager.create(tmp_path / "project")
        plugins = project.plugins_dir
        target = project.scene_path("authored")
    plugin = plugins / "save_before_open.py"
    plugin_source = (
        "from pathlib import Path\n"
        "from simworld import system\n"
        "@system(stage='update', order=43)\n"
        "def opened_plugin_version(world):\n"
        "    world.resources['opened_plugin_version'] = 1\n"
        "def setup(world):\n"
        f"    with Path({str(marker)!r}).open('a') as stream: stream.write('x')\n")
    plugin.write_text(plugin_source, encoding="utf-8")
    if operation == "scene":
        session.world.load_plugins(plugins)
    else:
        app.call(session.open_project, project.root)
        assert not app.last_error
    app.call(session.define_schema, ComponentSchema("SameTargetData", [FieldSchema("score", "int", 4)]))
    entity = app.call(session.create_entity, {"SameTargetData": {"score": 7}}, position=(1, 1))
    app.call(session.add_component, entity, Brain.of("random_walk", step=0))
    if operation != "first_project_save":
        app.call(session.save_scene, target)
        assert not app.last_error
    else:
        assert session.scene_path is None and session.project.main_scene_path() is None
    app.call(session.set_field, entity, Position, "x", 2)
    old_world = session.world
    old_policy = session.world.get(entity, Brain).get_policy()
    session.world.resources["opaque_open_resource"] = object()
    session.world.resources["authored_json_resource"] = {"kept": True}
    plugin.write_text(plugin_source.replace("['opened_plugin_version'] = 1", "['opened_plugin_version'] = 2"),
                      encoding="utf-8")
    row = app.open_window("Entities").form.rows[f"entity.{entity}.Position.x"]
    row.input.setText("3.5")
    expected_schemas = session.schemas.to_list()
    assert marker.read_text() == "x"
    monkeypatch.setattr(app, "ask_unsaved", lambda: "save")
    monkeypatch.setattr(app, "ask_drafts", lambda drafts: "apply")
    monkeypatch.setattr(app, "choose_scene", lambda **kwargs: str(target))

    assert app.document_action("open" if operation == "scene" else "open_project",
                               target if operation == "scene" else project.root), app.last_error

    assert session.scene_path == target and not session.dirty
    assert session.world is not old_world
    assert session.world.get(entity, Position).x == 3.5
    assert session.world.get(entity, "SameTargetData").score == 7
    assert session.world.get(entity, Brain).policy is None
    assert old_world.get(entity, Brain).policy is old_policy
    assert "opaque_open_resource" not in session.world.resources
    assert session.world.resources["authored_json_resource"] == {"kept": True}
    assert session.schemas.to_list() == expected_schemas
    saved = json.loads(target.read_bytes())
    assert saved["schemas"] == expected_schemas
    assert next(fields["x"] for saved_entity, fields in saved["world"]["components"]["Position"]
                if saved_entity == entity) == 3.5
    assert marker.read_text() == "xxx", "The overlapping Open must load the newly saved data into a fresh world."
    session.world.step()
    assert session.world.resources["opened_plugin_version"] == 2
    if operation == "scene":
        assert session.project is None
    else:
        assert session.project.root == project.root and session.project.main_scene_path() == target


def test_typed_paths_expand_home_without_writing_outside_the_workspace(desktop, monkeypatch):
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("~/chosen.scene.json", True))
    assert desktop.choose_scene_path() == str(Path.home() / "chosen.scene.json")
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("~/chosen-project", True))
    assert desktop.choose_project_path() == str(Path.home() / "chosen-project")

