"""Recovery adoption is atomic with respect to the active editor document."""

from copy import deepcopy
from hashlib import sha256
import json

import pytest

from simworld import Brain, COMPONENTS, Position, World
from simworld.brains import BRAINS, BRAIN_FUNCTIONS
from simworld.editor import ComponentSchema, EditorSession, FieldSchema, SceneError
from simworld.editor.recovery import RecoveryCapture, RecoveryStore, capture_recovery
from simworld.editor.state import store_order, world_fingerprint
from simworld.modules import MODULES
from tests.editor_helpers import build_demo


@pytest.fixture(autouse=True)
def isolate_recovery_registrations():
    """Plugins can publish more than just component definitions."""
    registries = (COMPONENTS, BRAINS, BRAIN_FUNCTIONS, MODULES)
    saved = [dict(registry.items()) for registry in registries]
    try:
        yield
    finally:
        for registry, original in zip(registries, saved):
            registry._items.clear()
            registry._items.update(original)


def _saved_registries():
    return [dict(registry.items()) for registry in
            (COMPONENTS, BRAINS, BRAIN_FUNCTIONS, MODULES)]


def _active_document():
    world = World(3, 2, seed=72)
    entity = world.spawn(Position(1, 1), name="keep-current")
    session = EditorSession(world)
    session.set_field(entity, Position, "x", 2)
    session.select(entity)
    return session


def _document_state(session):
    return {
        "world": session.world,
        "state": world_fingerprint(session.world),
        "order": store_order(session.world),
        "history": session.history.token,
        "undo": session.history.labels(),
        "selection": list(session.selection),
        "mode": session.mode,
        "snapshot": session._snapshot,
        "identity": session.document_id,
        "path": session.scene_path,
        "dirty": session.dirty,
        "schemas": session.schemas.to_list(),
        "metadata": deepcopy(session.editor_meta()),
        "registries": _saved_registries(),
    }


def _assert_document_unchanged(session, before):
    assert session.world is before["world"]
    assert session._snapshot is before["snapshot"]
    assert _document_state(session) == before


def _change_scene(capture, change):
    """Keep storage checksums valid while exercising semantic validation."""
    manifest, members = deepcopy(capture.manifest), dict(capture.members)
    scene = json.loads(members["scene.scene.json"])
    change(scene)
    payload = json.dumps(scene, ensure_ascii=False, allow_nan=False).encode("utf-8")
    members["scene.scene.json"] = payload
    manifest["members"]["scene.scene.json"] = {
        "bytes": len(payload), "sha256": sha256(payload).hexdigest()}
    return RecoveryCapture(manifest, members)


def test_restore_roundtrips_authored_fields_order_rng_and_embedded_schemas(tmp_path):
    original = EditorSession(build_demo(seed=19))
    original.define_schema(ComponentSchema("RecoveredData", [FieldSchema("score", "int", 3)]))
    original.world.spawn(COMPONENTS.get("RecoveredData").cls(9), name="scored")
    source = tmp_path / "manual.scene.json"
    original.save_scene(source, layers="sidecar")
    first = original.world.entities()[0]
    original.set_field(first, Position, "x", 4)
    original.world.layers["food"].data[0, 0] = 2.75
    original.world.rng.uniform(size=13)
    original.viewport.camera.cx = 6.5
    capture = capture_recovery(original)
    store = RecoveryStore(tmp_path / "recovery")
    store.write(capture)
    expected = world_fingerprint(original.world), store_order(original.world)
    saved_manual_scene = source.read_bytes()
    # Recovery must use its own bytes rather than the original manual sidecar.
    (tmp_path / "manual.layers.npz").unlink()
    COMPONENTS.unregister("RecoveredData")

    current = _active_document()
    previous_identity = current.document_id
    restored = current.restore_recovery(store, original.document_id)

    assert restored is current.world and restored is not original.world
    assert (world_fingerprint(restored), store_order(restored)) == expected
    assert restored.rng.uniform(size=8).tolist() == original.world.rng.uniform(size=8).tolist()
    assert current.schemas.to_list() == original.schemas.to_list()
    assert current.viewport.camera.cx == 6.5
    assert current.scene_path == source.resolve() and current.scene_name == original.scene_name
    assert current.document_id not in (original.document_id, previous_identity)
    assert current.dirty and current.mode == "edit"
    assert not current.history.can_undo and not current.history.can_redo
    assert current.selection == []
    assert source.read_bytes() == saved_manual_scene


@pytest.mark.parametrize("damage", ["world", "metadata"])
def test_semantic_restore_failure_keeps_document_and_generated_registrations(tmp_path, damage):
    source = EditorSession(World(2, 2))
    source.define_schema(ComponentSchema("RecoveredOnly", [FieldSchema("value", "int", 4)]))
    capture = capture_recovery(source)
    COMPONENTS.unregister("RecoveredOnly")
    def change(scene):
        if damage == "world":
            scene["world"]["components"] = {"Position": "invalid component rows"}
        else:
            scene["editor"]["tool"] = "invalid recovery tool"
    store = RecoveryStore(tmp_path)
    store.write(_change_scene(capture, change))
    current = _active_document()
    before = _document_state(current)

    with pytest.raises(SceneError):
        current.restore_recovery(store, source.document_id)

    _assert_document_unchanged(current, before)
    assert "RecoveredOnly" not in COMPONENTS


def test_corrupt_recovery_preserves_active_document(tmp_path):
    source = EditorSession(World(2, 2))
    store = RecoveryStore(tmp_path)
    bundle = store.write(capture_recovery(source))
    (bundle / "layers.npz").write_bytes(b"interrupted archive")
    current = _active_document()
    before = _document_state(current)
    with pytest.raises(SceneError):
        current.restore_recovery(store, source.document_id)
    _assert_document_unchanged(current, before)


def test_restored_scene_keeps_available_project_association(tmp_path):
    from simworld.editor.project import ProjectManager
    project = ProjectManager.create(tmp_path / "project", name="Recovered project")
    source = EditorSession(World(2, 2), project=project)
    scene_path = project.scene_path("authored")
    source.save_scene(scene_path)
    source.world.resources["unsaved_authored_value"] = 17
    store = RecoveryStore(tmp_path / "recovery")
    store.write(capture_recovery(source))
    current = _active_document()

    current.restore_recovery(store, source.document_id)

    assert current.project.root == project.root
    assert current.project.name == "Recovered project"
    assert current.scene_path == scene_path
    assert current.world.resources["unsaved_authored_value"] == 17
    assert current.dirty


def test_broken_view_callback_cannot_turn_committed_restore_into_failed_restore(tmp_path):
    source = EditorSession(World(2, 2))
    source.world.resources["restored"] = True
    store = RecoveryStore(tmp_path)
    store.write(capture_recovery(source))
    current = _active_document()
    def broken_view(topic):
        raise RuntimeError("detached view no longer exists")
    current.subscribe(broken_view)
    observed = []
    current.subscribe(lambda topic: observed.append((topic, current.world)))

    restored = current.restore_recovery(store, source.document_id)

    assert restored.resources["restored"] and current.dirty
    assert observed and all(world is restored for _, world in observed)


@pytest.mark.parametrize("mode", ["play", "paused"])
def test_failed_recovery_keeps_live_preview_and_its_stop_snapshot(tmp_path, mode):
    source = EditorSession(World(2, 2))
    store = RecoveryStore(tmp_path)
    capture = _change_scene(capture_recovery(source), lambda scene:
                            scene["world"].update(components={"Position": "invalid rows"}))
    store.write(capture)
    current = _active_document()
    current.play()
    if mode == "paused":
        current.pause()
    before = _document_state(current)
    with pytest.raises(SceneError):
        current.restore_recovery(store, source.document_id)
    _assert_document_unchanged(current, before)


def _plugin_recovery(tmp_path):
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    executed, fail = tmp_path / "executed", tmp_path / "fail-after-registration"
    path = plugins / "recovery_test.py"
    path.write_text(
        "from pathlib import Path\n"
        "from simworld import component, brain, brain_function, module, Policy\n"
        f"Path({str(executed)!r}).touch()\n"
        "@component\nclass RecoveryPluginData:\n    value: int = 3\n"
        f"if Path({str(fail)!r}).exists():\n"
        "    @component\n    class RecoveryLeakedData:\n        value: int = 8\n"
        "    @brain('recovery_leaked_policy')\n"
        "    class LeakedPolicy(Policy):\n        def decide(self, world, entity): pass\n"
        "    @brain_function('recovery_leaked_function')\n"
        "    def leaked_function(world, entity): pass\n"
        "    @module('recovery_leaked_module')\n"
        "    def leaked_module(world): pass\n"
        "    raise RuntimeError('failure after all registrations')\n",
        encoding="utf-8")
    source = EditorSession(World(2, 2))
    source.world.load_plugins(plugins)
    source.world.spawn(COMPONENTS.get("RecoveryPluginData").cls(7))
    store = RecoveryStore(tmp_path / "recovery")
    store.write(capture_recovery(source))
    executed.unlink()
    return source, store, path, executed, fail


def test_plugin_recovery_requires_explicit_execution_choice(tmp_path):
    source, store, _, executed, _ = _plugin_recovery(tmp_path)
    current = _active_document()
    before = _document_state(current)
    with pytest.raises(SceneError):
        current.restore_recovery(store, source.document_id)
    assert not executed.exists()
    _assert_document_unchanged(current, before)


def test_changed_plugin_is_rejected_before_any_code_execution(tmp_path):
    source, store, path, executed, _ = _plugin_recovery(tmp_path)
    path.write_text(f"from pathlib import Path\nPath({str(executed)!r}).touch()\n")
    current = _active_document()
    before = _document_state(current)
    with pytest.raises(SceneError):
        current.restore_recovery(store, source.document_id, allow_plugins=True)
    assert not executed.exists()
    _assert_document_unchanged(current, before)


def test_missing_plugin_is_rejected_before_any_code_execution(tmp_path):
    source, store, path, executed, _ = _plugin_recovery(tmp_path)
    path.unlink()
    current = _active_document()
    before = _document_state(current)
    with pytest.raises(SceneError):
        current.restore_recovery(store, source.document_id, allow_plugins=True)
    assert not executed.exists()
    _assert_document_unchanged(current, before)


def test_failing_plugin_rolls_back_every_process_global_registry(tmp_path):
    source, store, _, executed, fail = _plugin_recovery(tmp_path)
    fail.touch()  # The prerequisite file and its captured hash remain unchanged.
    current = _active_document()
    before = _document_state(current)
    with pytest.raises(SceneError):
        current.restore_recovery(store, source.document_id, allow_plugins=True)
    assert executed.exists(), "The test must reach execution, beyond hash preflight."
    _assert_document_unchanged(current, before)
    assert "RecoveryLeakedData" not in COMPONENTS
    assert "recovery_leaked_policy" not in BRAINS
    assert "recovery_leaked_function" not in BRAIN_FUNCTIONS
    assert "recovery_leaked_module" not in MODULES


def test_changed_plugin_directory_cannot_execute_unlisted_files(tmp_path):
    source, store, path, executed, _ = _plugin_recovery(tmp_path)
    unrelated = tmp_path / "unrelated-code-executed"
    (path.parent / "newly_added.py").write_text(
        f"from pathlib import Path\nPath({str(unrelated)!r}).touch()\n")
    current = _active_document()
    before = _document_state(current)
    with pytest.raises(SceneError):
        current.restore_recovery(store, source.document_id, allow_plugins=True)
    assert not executed.exists() and not unrelated.exists()
    _assert_document_unchanged(current, before)


def test_approved_unchanged_plugin_restore_restores_behavior_definitions(tmp_path):
    source, store, _, executed, _ = _plugin_recovery(tmp_path)
    current = _active_document()
    current.restore_recovery(store, source.document_id, allow_plugins=True)
    assert executed.exists()
    assert current.world.plugin_names() == ["plugin:recovery_test"]
    assert current.world.get(current.world.entities()[0], "RecoveryPluginData").value == 7
    assert current.dirty


def test_restore_preserves_plugin_directory_order_and_policy_decision(tmp_path):
    """Alphabetical directory order can change which policy owns a shared name."""
    directories = []
    for name, distance in (("z_first", 1), ("a_last", 2)):
        directory = tmp_path / name
        directory.mkdir()
        (directory / (name + ".py")).write_text(
            "from simworld import brain, Policy, Move\n"
            "@brain('recovery_directory_order')\n"
            "class OrderedPolicy(Policy):\n"
            f"    def decide(self, world, entity): return Move({distance}, 0)\n",
            encoding="utf-8")
        directories.append(directory)
    source = EditorSession(World(3, 2))
    for directory in directories:
        source.world.load_plugins(directory)
    entity = source.world.spawn(Brain.of("recovery_directory_order"))
    expected = source.world.get(entity, Brain).get_policy().decide(source.world, entity)
    assert expected.dx == 2
    store = RecoveryStore(tmp_path / "recovery")
    store.write(capture_recovery(source))
    current = _active_document()

    restored = current.restore_recovery(store, source.document_id, allow_plugins=True)

    assert restored.plugin_names() == source.world.plugin_names() == ["plugin:z_first", "plugin:a_last"]
    assert restored.plugin_dirs == [str(directory.resolve()) for directory in directories]
    decision = restored.get(entity, Brain).get_policy().decide(restored, entity)
    assert (decision.dx, decision.dy) == (expected.dx, expected.dy)


def test_dismiss_hides_only_selected_generation_without_deleting_members(tmp_path):
    source = EditorSession(World(2, 2))
    store = RecoveryStore(tmp_path)
    first = capture_recovery(source)
    bundle = store.write(first)
    original_members = {p.name: p.read_bytes() for p in bundle.iterdir()}
    store.dismiss(source.document_id, first.manifest["bundle_id"])
    assert not any(entry.document_id == source.document_id for entry in store.discover())
    assert {p.name: p.read_bytes() for p in bundle.iterdir()} == original_members
    assert store.current(source.document_id).manifest["bundle_id"] == first.manifest["bundle_id"]
    second = capture_recovery(source)
    store.write(second)
    entry = next(entry for entry in store.discover() if entry.document_id == source.document_id)
    assert entry.status == "valid" and entry.bundle_id == second.manifest["bundle_id"]

