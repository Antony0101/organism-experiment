import pytest

from simworld import World, Position
from simworld.editor import Command, CreateEntity, SetField, ValidationError, EditorModeError
from tests.editor_helpers import state


@pytest.fixture
def session(tmp_path):
    from simworld.editor.session import EditorSession
    from simworld.editor.scenes import RecentFiles
    return EditorSession(World(10, 8), recent=RecentFiles(tmp_path / "recent.json"), viewport_size=(100, 80))


def test_session_ownership_dirty_title_history_and_notifications(session):
    s = session
    assert s.mode == "edit" and not s.dirty and s.title == "untitled"
    assert (s.viewport.camera.cx, s.viewport.camera.cy) == (5, 4)
    topics = []
    unsubscribe = s.subscribe(topics.append)
    cmd = s.execute(CreateEntity([Position(2, 3)]))
    assert s.dirty and s.title == "untitled*" and topics == ["world"]
    assert s.undo() == "Create entity" and not s.dirty
    assert s.redo() == "Create entity" and s.dirty
    # Simulate a saved token; actual scene save belongs to Step164.
    s._clean_token = s.history.token
    s.history.seal()
    s.execute(SetField(cmd.entity, Position, "x", 5))
    assert s.dirty
    s.undo()
    assert not s.dirty
    unsubscribe()
    count = len(topics)
    s.redo()
    assert len(topics) == count
    assert [e.message for e in s.log.entries()][-1].startswith("Redo:")


def test_session_run_logs_domain_errors_execute_raises_and_programming_errors_escape(session):
    class Bad(Command):
        def do(self, world):
            raise ValidationError("invalid edit")
    before = state(session.world)
    assert session.run(Bad()) is None
    assert session.log.error_count == 1 and not session.dirty
    with pytest.raises(ValidationError):
        session.execute(Bad())
    class Bug(Command):
        def do(self, world):
            raise RuntimeError("programming bug")
    with pytest.raises(RuntimeError):
        session.run(Bug())
    assert state(session.world) == before
    session.mode = "paused"
    with pytest.raises(EditorModeError, match="press Stop first"):
        session.execute(CreateEntity())
    assert session.run(CreateEntity()) is None
    for operation in (session.undo, session.redo):
        with pytest.raises(EditorModeError):
            operation()
    with pytest.raises(EditorModeError):
        with session.transaction("guarded"):
            pass


def test_session_transaction_commit_rollback_invalidates_and_notifies(session, monkeypatch):
    calls, topics = [], []
    original = session.world._paths_changed
    def changed():
        calls.append(1)
        original()
    monkeypatch.setattr(session.world, "_paths_changed", changed)
    session.subscribe(topics.append)
    before = state(session.world)
    with session.transaction("Create pair"):
        session.execute(CreateEntity([Position(1, 1)]))
        session.execute(CreateEntity([Position(2, 2)]))
    assert session.history.labels() == ["Create pair"]
    assert session.dirty and topics[-1] == "world"
    session.undo()
    assert state(session.world) == before and not session.dirty
    calls.clear()
    topics.clear()
    with pytest.raises(ValidationError):
        with session.transaction("rollback"):
            session.execute(CreateEntity([Position(3, 3)]))
            raise ValidationError("rollback")
    assert state(session.world) == before and not session.dirty
    assert len(calls) >= 2 and topics[-1] == "world"  # edit and restoration


def test_session_noop_and_project_title(session, tmp_path):
    from simworld.editor.project import ProjectManager
    session.project = ProjectManager.create(tmp_path / "project", name="Habitat")
    assert session.title == "untitled - Habitat"
    assert session.undo() is None and session.redo() is None
    session._misc_dirty = True
    assert session.title == "untitled* - Habitat"


def test_session_selection_order_additive_toggle_primary_and_clear(session):
    a, b, c = [session.world.spawn() for _ in range(3)]
    topics = []
    session.subscribe(topics.append)
    assert session.select([b, a, b, 0, -1]) == [b, a]
    assert session.primary == a and topics == ["selection"]
    session.select([b, a])
    assert topics == ["selection"]  # unchanged selection does not invalidate views
    assert session.select([c, a], additive=True) == [b, c, a]
    assert session.primary == a
    session.toggle_select(c)
    assert session.selection == [b, a]
    session.toggle_select(c)
    assert session.selection == [b, a, c] and session.primary == c
    session.select({c, b, a})
    assert session.selection == sorted([a, b, c])
    session.clear_selection()
    assert session.selection == [] and session.primary is None and not session.dirty


def test_session_deletion_prunes_selection_and_emits_selection_before_world(session):
    from simworld.editor import DeleteEntity
    a, b = session.world.spawn(), session.world.spawn()
    session.select([a, b])
    topics = []
    session.subscribe(topics.append)
    session.execute(DeleteEntity(b))
    assert session.selection == [a] and session.primary == a
    assert topics == ["selection", "world"]
    session.undo()
    assert session.selection == [a]  # undo restores data, not previous UI selection
    session.mode = "play"
    session.select(b)
    assert session.primary == b  # view-only selection remains available


def test_session_create_defaults_supplied_positions_and_prefab_capture(session):
    from simworld import Appearance
    entity = session.create_entity(name="Agent")
    assert session.primary == entity and session.world.get(entity, Position) == Position(5, 4)
    source = Position(1, 2)
    second = session.create_entity([source, Appearance()], select=False)
    assert session.primary == entity and session.world.get(second, Position) == source
    assert session.world.get(second, Position) is not source
    third = session.create_entity({"Position": {"x": 2}}, position=(3, 6))
    assert session.world.get(third, Position) == Position(3, 6)
    session.viewport.camera.cx, session.viewport.camera.cy = -5, 900
    edge = session.create_entity()
    assert session.world.get(edge, Position) == Position(0, 8 - 1e-6)
    session.select(second)
    session.define_prefab_from_selection("agent")
    assert session.world.prefabs["agent"]["Position"] == {"x": 1, "y": 2}
    spawned = session.spawn_prefab("agent", position=(7, 5), name="Spawned")
    assert session.primary == spawned and session.world.get(spawned, Position) == Position(7, 5)
    session.clear_selection()
    with pytest.raises(ValidationError):
        session.define_prefab_from_selection("missing")


def test_session_duplicate_and_overlapping_recursive_delete_are_single_exact_groups(session):
    from simworld.components import Parent
    a = session.world.spawn(Position(1, 1), name="Parent")
    b = session.world.spawn(Position(2, 2), Parent(a), name="Child")
    c = session.world.spawn(Position(3, 3), Parent(b), name="Grandchild")
    before = state(session.world)
    session.select([a, b])
    copies = session.duplicate_entities()
    assert session.selection == copies and len(copies) == 2 and len(session.history) == 1
    after = state(session.world)
    session.undo()
    assert state(session.world) == before
    session.redo()
    assert state(session.world) == after
    session.undo()
    session.select([a, b])
    assert set(session.delete_entities()) == {a, b, c}
    assert session.selection == [] and len(session.history) == 1
    session.undo()
    assert state(session.world) == before
    session.redo()
    assert session.world.entities() == []
    session.undo()
    # Nonrecursive deletion reparents direct children.
    session.delete_entities([b], recursive=False)
    assert session.world.get(c, Parent).entity == a
    session.undo()
    assert state(session.world) == before


@pytest.mark.parametrize("operation", ["rename", "reparent", "field", "add", "remove", "setting", "module",
                                       "system_enabled", "system_order", "system_stage", "system_every", "define_terrain", "edit_terrain", "delete_prefab",
                                       "create", "spawn", "capture"])
def test_session_edit_facades_roundtrip_and_guard_mode(session, operation):
    from simworld import Appearance
    world = session.world
    a = world.spawn(Position(1, 2), Appearance(), name="Agent")
    b = world.spawn()
    world.define_terrain("land", 0, color=(30, 50, 80))
    world.define_prefab("agent", {"Position": {}})
    operations = {
        "rename": lambda: session.rename_entity(a, "Renamed"),
        "reparent": lambda: session.reparent_entity(a, b),
        "field": lambda: session.set_field(a, Position, "x", 5),
        "add": lambda: session.add_component(b, Position, {"x": 3}),
        "remove": lambda: session.remove_component(a, Appearance),
        "setting": lambda: session.set_setting("dt", .5),
        "module": lambda: session.set_module_enabled("core", False),
        "system_enabled": lambda: session.set_system_enabled("spatial_sync", False),
        "system_order": lambda: session.set_system_order("spatial_sync", -300),
        "system_stage": lambda: session.set_system_stage("spatial_sync", "late"),
        "system_every": lambda: session.set_system_every("spatial_sync", 3),
        "define_terrain": lambda: session.define_terrain("water", 1, color=(10, 30, 100)),
        "edit_terrain": lambda: session.edit_terrain("land", move_cost=2),
        "delete_prefab": lambda: session.delete_prefab("agent"),
        "create": lambda: session.create_entity(name="Created"),
        "spawn": lambda: session.spawn_prefab("agent", position=(4, 5)),
        "capture": lambda: (session.select(a), session.define_prefab_from_selection("captured")),
    }
    before = state(world)
    operations[operation]()
    after = state(world)
    assert after != before and len(session.history) == 1
    session.undo()
    assert state(world) == before
    session.redo()
    assert state(world) == after
    session.mode = "paused"
    with pytest.raises(EditorModeError):
        operations[operation]()
    assert state(world) == after


def test_session_workflow_guard_precedes_validation_and_failed_group_is_atomic(session):
    from simworld.errors import StaleEntityError
    session.mode = "play"
    for action in (lambda: session.create_entity(), lambda: session.delete_entities(),
                   lambda: session.duplicate_entities(), lambda: session.spawn_prefab("unknown"),
                   lambda: session.define_prefab_from_selection("empty")):
        with pytest.raises(EditorModeError):
            action()
    session.mode = "edit"
    before = state(session.world)
    with pytest.raises(ValidationError):
        session.create_entity(position=(float("nan"), 3))
    assert state(session.world) == before
    a = session.world.spawn(Position(1, 2), name="Agent")
    before = state(session.world)
    with pytest.raises(StaleEntityError):
        session.delete_entities([a, 0])
    assert state(session.world) == before and not session.history.can_undo
