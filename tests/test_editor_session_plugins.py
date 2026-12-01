import os

import pytest

from simworld import Position
from simworld.registry import COMPONENTS
from simworld.editor import EditorSession, EditorModeError, ComponentSchema, FieldSchema
from simworld.editor.scenes import RecentFiles
from tests.editor_helpers import state


@pytest.fixture
def session(tmp_path, clean_components):
    s = EditorSession(recent=RecentFiles(tmp_path / "recent.json"))
    s.new_project(tmp_path / "project")
    return s


def test_schema_facades_migrate_and_undo_registration_instances_and_dirty(session):
    s = session
    s.define_schema(ComponentSchema("Territory", [FieldSchema("strength", default=2)]))
    assert s.dirty and "Territory" in COMPONENTS
    cls = COMPONENTS.get("Territory").cls
    entity = s.create_entity({"Territory": {}}, select=False)
    old = s.world.get(entity, "Territory")
    before = state(s.world)
    s.define_schema(ComponentSchema("Territory", [FieldSchema("strength", default=3), FieldSchema("radius", default=4)]))
    assert s.world.get(entity, "Territory").radius == 4
    s.undo()
    assert state(s.world) == before and COMPONENTS.get("Territory").cls is cls
    assert s.world.get(entity, "Territory") is old
    s.remove_schema("Territory")
    assert "Territory" not in COMPONENTS and s.world.has(entity, Position)
    s.undo()
    assert state(s.world) == before and s.world.get(entity, "Territory") is old
    s.undo(); s.undo()
    assert not s.dirty and "Territory" not in COMPONENTS


def test_component_reload_migrates_clears_history_and_failed_reload_preserves_it(session):
    s = session
    path = s.project.new_plugin_file("probe", 'from simworld import component\n@component\nclass Probe:\n    value: float = 1.0\n')
    s.project.load_plugins(s.world)
    entity = s.create_entity({"Probe": {"value": 7}})
    s.set_field(entity, "Probe", "value", 8)
    path.write_text('from simworld import component\n@component\nclass Probe:\n    value: float = 2.0\n    extra: float = 3.0\n')
    s.reload_plugin("probe")
    assert s.world.get(entity, "Probe").value == 8 and s.world.get(entity, "Probe").extra == 3
    assert not s.history.can_undo and s.dirty
    assert any(e.level == "warning" and "history" in e.message.lower() for e in s.log.entries())
    s.set_field(entity, "Probe", "value", 9)
    before, token, cls = state(s.world), s.history.token, COMPONENTS.get("Probe").cls
    path.write_text("invalid syntax !")
    assert s.reload_plugin("probe") is None
    assert state(s.world) == before and s.history.token == token and COMPONENTS.get("Probe").cls is cls
    assert s.log.entries()[-1].source == "plugin:probe"
    s.step_once()
    for action in (lambda: s.reload_plugin("probe"), s.reload_changed_plugins,
                   lambda: s.define_schema(ComponentSchema("Blocked")), lambda: s.remove_schema("Probe")):
        with pytest.raises(EditorModeError):
            action()
    s.stop()


def test_changed_system_plugin_reload_keeps_history_and_acknowledges_success_only(session):
    s = session
    source = 'from simworld import system\n@system\ndef probe(w):\n    w.resources["probe"] = 1\n'
    path = s.project.new_plugin_file("probe", source)
    s.project.load_plugins(s.world)
    s.create_entity()
    token = s.history.token
    stamp = path.stat().st_mtime_ns
    path.write_text(source.replace("= 1", "= 2"))
    os.utime(path, ns=(stamp - 1000000, stamp - 1000000))
    assert s.reload_changed_plugins() == ["plugin:probe"]
    assert s.history.token == token and s.project.changed_plugins(s.world) == []
    s.play(); s.step_once()
    assert s.world.resources["probe"] == 2
    s.stop()
