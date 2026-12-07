"""Reviewed first activation and reload share exact-byte registration rollback."""
from copy import deepcopy
from dataclasses import fields, FrozenInstanceError
from hashlib import sha256
import os
from pathlib import Path
import sys
from types import ModuleType

import pytest

from simworld import PluginError, UnknownModuleError, World
from simworld.brains import BRAINS, BRAIN_FUNCTIONS
from simworld.editor import EditorModeError, EditorSession, world_fingerprint, store_order
from simworld.editor.documents import prepare_new_world
from simworld.editor.errors import ValidationError
from simworld.editor.project import ProjectManager
from simworld.editor.scenes import load_scene
from simworld.editor.source_activation import prepare_plugin_activation
from simworld.editor.source_drafts import SourceDraftStore
from simworld.editor.system_templates import prepare_system_template
from simworld.modules.base import MODULES
from simworld.registry import COMPONENTS, active_world


SOURCE = '''from simworld import system
from simworld.plugin import current_world
current_world().resources['activated_file'] = __file__

@system(name='weather_update', stage='update', order=5, every=2)
def weather_update(world):
    world.resources['weather_result'] = world.resources.get('weather_result', 0) + 1
'''


@pytest.fixture(autouse=True)
def registries():
    before = [(registry, dict(registry.items())) for registry in (COMPONENTS, BRAINS, BRAIN_FUNCTIONS, MODULES)]
    try:
        yield
    finally:
        for registry, items in before:
            registry._items.clear()
            registry._items.update(items)


@pytest.fixture
def session(tmp_path):
    session = EditorSession(World(seed=85))
    session.project = ProjectManager.create(tmp_path / 'project')
    return session


def write_source(session, source=SOURCE, name='weather'):
    path = session.project.plugins_dir / (name + '.py')
    path.write_text(source, encoding='utf-8')
    return path


def snapshot(session):
    world = session.world
    return (world_fingerprint(world), store_order(world), deepcopy(world.rng.bit_generator.state),
            session.history.token, session.dirty, session._reload_serial,
            tuple((id(registry._items), tuple(registry.items()))
                  for registry in (COMPONENTS, BRAINS, BRAIN_FUNCTIONS, MODULES)),
            tuple((name, id(value), value.applied_source_digest) for name, value in world.modules.items()),
            tuple((name, id(value), id(value.fn), value.seq) for name, value in world._systems.items()),
            tuple((event, tuple(map(id, definitions))) for event, definitions in world.events.handlers.items()),
            tuple((name, id(value), tuple(getattr(value, field.name) for field in fields(value)))
                  for name, value in world.actions.defs.items()),
            tuple((name, id(value)) for name, value in world.layers.items()),
            world.scheduler._seq, world.events._seq, tuple(world.scheduler.stages),
            id(world.plugin_dirs), tuple(world.plugin_dirs), world._current_module, world._reload_layers)


def test_preparation_is_frozen_review_without_execution_registration_or_history(session):
    path = write_source(session)
    session.create_entity()
    before = snapshot(session)
    sealed = session.history._sealed
    plan = prepare_plugin_activation(session, 'weather', path=path)
    assert plan.plugin == 'plugin:weather' and plan.path == path
    assert plan.document_id == session.document_id and plan.project_root == session.project.root
    assert plan.disk_text == SOURCE and plan.disk_digest == sha256(path.read_bytes()).hexdigest()
    assert plan.applied_digest is None and not plan.is_loaded
    assert plan.validate_binding(session) is plan and plan.validate_current(session) is plan
    with pytest.raises(FrozenInstanceError):
        plan.path = path.with_name('other.py')
    assert snapshot(session) == before and 'activated_file' not in session.world.resources
    assert session.history._sealed == sealed


def test_selected_first_activation_executes_only_reviewed_file_preserves_history_and_notifies_once(session):
    path = write_source(session)
    neighbor = write_source(session, 'raise AssertionError("unselected neighbor executed")\n', name='neighbor')
    session.create_entity()
    token = session.history.token
    topics = []
    session.subscribe(topics.append)
    plan = prepare_plugin_activation(session, 'weather')
    assert plan.activate(session) == ['weather_update']
    assert topics == ['world']
    assert session.history.token == token and session.history._sealed
    assert session.dirty and session._reload_serial == 1
    assert session.world.plugin_dirs == [str(path.parent)]
    assert session.project.changed_plugins(session.world) == []
    assert neighbor.read_text().startswith('raise AssertionError') and 'plugin:neighbor' not in session.world.modules
    state = session.world.modules['plugin:weather']
    assert state.options['file'] == str(path) and state.applied_source_digest == plan.disk_digest
    assert session.world.resources['activated_file'] == str(path)
    session.world.step()
    session.world.step()
    session.world.step()
    assert session.world.resources['weather_result'] == 2
    with pytest.raises(ValidationError, match='loaded plugin'):
        plan.validate_current(session)


FAILURE_REGISTRATIONS = '''from simworld import component, system, on, action, define_layer, brain, brain_function, Policy, module
from simworld.plugin import current_world
world = current_world()
@component
class ActivationTemporary:
    value: int = 1
@brain('random_walk')
class ActivationPolicy(Policy):
    def decide(self, world, entity):
        return None
@brain_function('activation_function')
def activation_function(world, entity):
    return None
@module('activation_module')
def activation_module(world):
    pass
world.use('activation_module')
world.scheduler.add_stage('activation_stage', before='late')
@system(stage='activation_stage')
def activation_update(world):
    pass
@on('activation_event')
def activation_event(world, event):
    pass
@action('activation_action')
def activation_action(world, entity, action):
    pass
define_layer('activation_layer', default=3)
world.actions.set_handler('move', lambda *args: None, cost=99)
world.plugin_dirs.append('/uncommitted/temporary/plugin/directory')
'''


@pytest.mark.parametrize('source', [
    'invalid Python !\n',
    FAILURE_REGISTRATIONS + 'raise ValueError("top-level rejected")\n',
    FAILURE_REGISTRATIONS + 'def setup(world):\n    raise RuntimeError("setup rejected")\n',
])
@pytest.mark.parametrize('loaded', [False, True])
def test_failed_activation_restores_all_registries_layers_stages_sequences_history_and_context(session, monkeypatch, source, loaded):
    path = write_source(session, SOURCE if loaded else source)
    if loaded:
        session.world.reload_plugin('weather', path=path)
        path.write_text(source)
    session.create_entity()
    session.world.define_layer('existing', default=7)
    original_module = ModuleType('simworld_plugin_weather')
    monkeypatch.setitem(sys.modules, original_module.__name__, original_module)
    plan = prepare_plugin_activation(session, 'weather')
    before = snapshot(session)
    topics = []
    session.subscribe(topics.append)
    assert plan.activate(session) is None
    assert snapshot(session) == before and topics == []
    assert ('plugin:weather' in session.world.modules) == loaded
    assert sys.modules[original_module.__name__] is original_module and active_world() is None
    assert session.log.entries()[-1].source == 'plugin:weather'
    assert path.read_text() == source


def test_unknown_engine_plugin_without_path_still_rejects_and_first_path_is_transactional(tmp_path):
    world = World()
    with pytest.raises(UnknownModuleError):
        world.reload_plugin('new_plugin')
    path = tmp_path / 'new_plugin.py'
    path.write_text('from simworld import system\n@system\ndef new_plugin_update(world):\n    pass\n')
    assert world.reload_plugin('new_plugin', path=path) == ['new_plugin_update']
    assert world.plugin_dirs == [str(tmp_path)]
    other = tmp_path / 'other.py'
    other.write_text('raise AssertionError("wrong owner executed")\n')
    old = world.modules['plugin:new_plugin']
    with pytest.raises(PluginError, match='already owned'):
        world.reload_plugin('new_plugin', path=other)
    assert world.modules['plugin:new_plugin'] is old


def test_existing_loaded_external_plugin_remains_explicitly_reloadable_without_source_write_authority(tmp_path):
    path = tmp_path / 'external.py'
    path.write_text(SOURCE)
    session = EditorSession(World())
    session.world.load_plugins(tmp_path)
    session.create_entity()
    token = session.history.token
    path.write_text(SOURCE.replace("get('weather_result', 0) + 1", "get('weather_result', 0) + 9"))
    plan = prepare_plugin_activation(session, 'external')
    assert plan.project_root is None and plan.is_loaded and plan.applied_digest != plan.disk_digest
    assert plan.activate(session) == ['weather_update'] and session.history.token == token
    session.world.step()
    assert session.world.resources['weather_result'] == 9


@pytest.mark.parametrize('kind', ['no_project', 'outside', 'nested', 'symlink_file', 'symlink_directory', 'different_stem'])
def test_new_activation_requires_existing_direct_owned_project_file(session, tmp_path, kind):
    path = write_source(session)
    selected = path
    if kind == 'no_project':
        session.project = None
    elif kind == 'outside':
        selected = tmp_path / 'weather.py'
        selected.write_text(SOURCE)
    elif kind == 'nested':
        selected = path.parent / 'nested' / path.name
        selected.parent.mkdir()
        selected.write_text(SOURCE)
    elif kind == 'symlink_file':
        other = tmp_path / 'weather.py'
        path.rename(other)
        path.symlink_to(other)
    elif kind == 'symlink_directory':
        moved = session.project.root / 'moved_plugins'
        path.parent.rename(moved)
        session.project.plugins_dir.symlink_to(moved, target_is_directory=True)
    else:
        selected = path.with_name('another.py')
        selected.write_text(SOURCE)
    before = snapshot(session)
    with pytest.raises(ValidationError):
        prepare_plugin_activation(session, 'weather', path=selected)
    assert snapshot(session) == before and 'activated_file' not in session.world.resources


@pytest.mark.parametrize('kind', ['document', 'project', 'contents', 'metadata', 'registration', 'stage'])
def test_review_stale_binding_or_same_mtime_content_rejects_without_activation(session, tmp_path, kind):
    path = write_source(session)
    session.world.reload_plugin('weather', path=path)
    plan = prepare_plugin_activation(session, 'weather')
    if kind == 'document':
        session.document_id = 'another-document'
    elif kind == 'project':
        session.project = ProjectManager.create(tmp_path / 'another_project')
    elif kind == 'contents':
        info = path.stat()
        changed = SOURCE.replace("get('weather_result', 0) + 1", "get('weather_result', 0) + 8")
        path.write_text(changed)
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
    elif kind == 'metadata':
        other = path.with_name('other.py')
        other.write_text(SOURCE)
        session.world.modules['plugin:weather'].options['file'] = str(other)
    elif kind == 'registration':
        session.world.reload_plugin('weather')
    else:
        session.set_system_stage('weather_update', 'late')
    before = snapshot(session)
    with pytest.raises(ValidationError):
        plan.validate_current(session)
    assert plan.activate(session) is None and snapshot(session) == before
    assert session.log.entries()[-1].source == 'plugin:weather'


def test_binding_validation_allows_explicit_source_save_but_rejects_live_schedule_or_function_drift(session):
    path = write_source(session)
    session.world.reload_plugin('weather', path=path)
    plan = prepare_plugin_activation(session, 'weather')
    path.write_text(SOURCE + '# explicitly saved new text\n')
    assert plan.validate_binding(session) is plan
    with pytest.raises(ValidationError, match='saved source changed'):
        plan.validate_current(session)
    definition = session.world._systems['weather_update']
    definition.fn = lambda world: None
    with pytest.raises(ValidationError, match='schedule changed'):
        plan.validate_binding(session)


@pytest.mark.parametrize('kind', ['handler', 'action', 'component', 'brain_function'])
def test_binding_validation_rejects_registration_drift_beyond_system_and_module_identity(session, kind):
    source = SOURCE + '''from simworld import on, action
@on('activation_event')
def activation_event(world, event):
    pass
@action('activation_action')
def activation_action(world, entity, action):
    pass
'''
    path = write_source(session, source)
    session.world.reload_plugin('weather', path=path)
    plan = prepare_plugin_activation(session, 'weather')
    if kind == 'handler':
        session.world.events.handlers['activation_event'][0].fn = lambda world, event: None
    elif kind == 'action':
        session.world.actions.defs['activation_action'].handler = lambda world, entity, action: None
    elif kind == 'component':
        from simworld import component
        @component
        class UnrelatedActivationSchema:
            value: int = 1
    else:
        BRAIN_FUNCTIONS.register('new_activation_function', lambda world, entity: None)
    with pytest.raises(ValidationError, match='schedule changed'):
        plan.validate_binding(session)


def test_exact_reviewed_bytes_are_executed_when_disk_changes_after_final_plan_check(session, monkeypatch):
    path = write_source(session)
    plan = prepare_plugin_activation(session, 'weather')
    replacement = SOURCE.replace("get('weather_result', 0) + 1", "get('weather_result', 0) + 9")
    original = session.world._exec_plugin_file

    def execute(source_path, **kwargs):
        path.write_text(replacement)
        return original(source_path, **kwargs)

    monkeypatch.setattr(session.world, '_exec_plugin_file', execute)
    assert plan.activate(session) == ['weather_update']
    assert path.read_text() == replacement
    assert session.world.modules['plugin:weather'].applied_source_digest == plan.disk_digest
    assert session.world.modules['plugin:weather'].applied_source_digest != sha256(path.read_bytes()).hexdigest()
    assert session.world.modules['plugin:weather'].options['file'] == str(path)
    session.world.step()
    assert session.world.resources['weather_result'] == 1


def test_late_reviewed_path_symlink_race_rejects_instead_of_retargeting_namespace_or_metadata(session, tmp_path, monkeypatch):
    path = write_source(session)
    plan = prepare_plugin_activation(session, 'weather')
    other = tmp_path / 'outside.py'
    other.write_text('raise AssertionError("outside source executed")\n')
    original = session.world._exec_plugin_file

    def execute(source_path, **kwargs):
        path.unlink()
        path.symlink_to(other)
        return original(source_path, **kwargs)

    monkeypatch.setattr(session.world, '_exec_plugin_file', execute)
    before = snapshot(session)
    assert plan.activate(session) is None and snapshot(session) == before
    assert 'plugin:weather' not in session.world.modules and 'activated_file' not in session.world.resources
    assert other.read_text().startswith('raise AssertionError')


def test_new_component_registration_clears_incompatible_history_but_failure_does_not(session):
    source = 'from simworld import component\n@component\nclass ActivationData:\n    value: int = 1\n'
    path = write_source(session, source)
    session.create_entity()
    assert session.history.can_undo
    assert prepare_plugin_activation(session, 'weather').activate(session) == []
    assert not session.history.can_undo and session.dirty
    assert any('component classes changed' in entry.message for entry in session.log.entries())
    session.create_entity()
    path.write_text(source.replace('= 1', '= 2') + 'raise RuntimeError("no activation")\n')
    before = snapshot(session)
    assert prepare_plugin_activation(session, 'weather').activate(session) is None
    assert session.history.can_undo and snapshot(session) == before


def test_removed_system_clears_enabled_only_history_with_specific_warning_and_matching_code_reload_preserves_it(session):
    path = write_source(session)
    assert prepare_plugin_activation(session, 'weather').activate(session) == ['weather_update']
    session.set_system_enabled('weather_update', False)
    token = session.history.token
    path.write_text(SOURCE + '# body-only revision\n')
    assert prepare_plugin_activation(session, 'weather').activate(session) == ['weather_update']
    assert session.history.token == token and session.history.can_undo
    session.undo()
    assert session.world._systems['weather_update'].enabled
    session.redo()
    assert not session.world._systems['weather_update'].enabled
    path.write_text('# deliberate removal of old system\n')
    assert prepare_plugin_activation(session, 'weather').activate(session) == []
    assert not session.history.can_undo and not session.history.can_redo
    assert any('systems were removed (weather_update)' in entry.message for entry in session.log.entries())
    assert session.dirty


def test_reconciled_schedule_overrides_persist_and_conflicting_source_defaults_roll_back(session):
    path = write_source(session)
    prepare_plugin_activation(session, 'weather').activate(session)
    session.set_system_stage('weather_update', 'late')
    session.set_system_every('weather_update', 3)
    path.write_text(SOURCE.replace("get('weather_result', 0) + 1", "get('weather_result', 0) + 4"))
    assert prepare_plugin_activation(session, 'weather').activate(session) == ['weather_update']
    current = session.world._systems['weather_update']
    assert current.stage == 'late' and current.every == 3
    for _ in range(4):
        session.world.step()
    assert session.world.resources['weather_result'] == 8
    path.write_text(SOURCE.replace("stage='update'", "stage='sense'"))
    before = snapshot(session)
    assert prepare_plugin_activation(session, 'weather').activate(session) is None
    assert snapshot(session) == before and session.world._systems['weather_update'] is current
    assert 'stage' in session.log.entries()[-1].message


def test_fresh_template_activation_records_portable_prerequisite_then_scene_reopens_with_schedule(session):
    assert session.world.plugin_dirs == []
    template = prepare_system_template(session, 'weather')
    template.publish(session)
    draft = SourceDraftStore().open_created(session, template)
    draft.text = draft.text.replace('    pass', "    world.resources['portable_weather'] = world.resources.get('portable_weather', 0) + 1")
    draft.save(session)
    assert prepare_plugin_activation(session, template.plugin).activate(session) == ['weather']
    session.set_system_stage('weather', 'late')
    session.set_system_every('weather', 3)
    target = session.project.scenes_dir / 'weather.scene.json'
    session.save_scene(target)
    restored, metadata = load_scene(target)
    assert metadata['plugin_dirs'] == ['../plugins']
    assert restored.plugin_dirs == [str(session.project.plugins_dir)]
    assert restored._systems['weather'].stage == 'late' and restored._systems['weather'].every == 3
    for _ in range(4):
        restored.step()
    assert restored.resources['portable_weather'] == 2


def test_activation_requires_edit_and_outside_scene_transaction(session):
    write_source(session)
    plan = prepare_plugin_activation(session, 'weather')
    with session.transaction('Scene draft'):
        with pytest.raises(ValidationError, match='transaction'):
            prepare_plugin_activation(session, 'weather')
        with pytest.raises(Exception, match='transaction'):
            plan.activate(session)
    session.step_once()
    with pytest.raises(ValidationError, match='Stop / Restore'):
        plan.validate_current(session)
    with pytest.raises(EditorModeError):
        plan.activate(session)
    session.stop()
    assert 'plugin:weather' not in session.world.modules
