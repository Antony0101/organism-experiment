"""Source ownership never imports plugins, constructs data or runs behavior."""
from copy import deepcopy
from dataclasses import FrozenInstanceError
import inspect
from pathlib import Path
import sys

import pytest

from simworld import Position, World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.project import ProjectManager
from simworld.editor.schema import ComponentSchema, FieldSchema
from simworld.editor.source_ownership import (SourceLocation, component_source, system_source,
                                            source_location)
from simworld.registry import COMPONENTS


PLUGIN = '''from simworld import component, system
from simworld.plugin import current_world
world = current_world()
world.resources['source_loads'] = world.resources.get('source_loads', 0) + 1

@component
class OwnershipProbe:
    value: float = 3

    def __post_init__(self):
        world.resources['source_constructs'] = True
        world.rng.random()

@system(name='ownership_update')
def ownership_update(world):
    world.resources['source_decisions'] = True
    world.rng.random()
'''


def snapshot(session):
    world = session.world
    return (world_fingerprint(world), store_order(world), deepcopy(world.rng.bit_generator.state),
            list(COMPONENTS.items()), session.schemas.to_list(), session.history.token,
            [(name, id(state), deepcopy(state.options)) for name, state in world.modules.items()],
            tuple(sys.modules))


def load_plugin(tmp_path, *, project=False):
    session = EditorSession(World(seed=13))
    if project:
        session.project = ProjectManager.create(tmp_path / 'project')
        path = session.project.plugins_dir / 'different_filename.py'
    else:
        path = tmp_path / 'different_filename.py'
    path.write_text(PLUGIN)
    session.world._exec_plugin_file(path, name='plugin:owned_alias')
    return session, path.resolve()


def test_source_description_is_frozen_and_has_readable_optional_location(tmp_path):
    path = tmp_path / 'source.py'
    location = SourceLocation('Python', 'example', path, 17, 'plugin:example', 'Read-only.')
    assert f'{path}:17' in location.describe() and 'Plugin: plugin:example' in location.describe()
    assert 'Owner: Python' in location.describe() and 'Module: example' in location.describe()
    with pytest.raises(FrozenInstanceError):
        location.path = None
    assert 'Source: (unavailable)' in SourceLocation('Python', '', None, None, None, '').describe()


def test_builtin_component_and_system_resolve_readonly_package_sources_without_changes():
    session = EditorSession(World(seed=13))
    before = snapshot(session)
    component = component_source(session, 'Position')
    system = system_source(session, 'brain_system')
    direct = source_location(session, Position)
    assert component == direct and component.owner == system.owner == 'Python package'
    assert component.path == Path(inspect.getsourcefile(Position)).resolve() and component.path.is_file()
    assert component.line is not None and component.line > 0
    assert system.path.name == 'brains.py' and system.line > 0
    assert component.plugin is system.plugin is None
    assert 'read-only' in component.describe() and before == snapshot(session)


def test_user_schema_routes_to_components_even_when_a_saved_definition_exists(tmp_path, clean_components):
    session = EditorSession(World(seed=13))
    session.project = ProjectManager.create(tmp_path / 'project')
    session.schemas.define(ComponentSchema('OwnershipSchema', [FieldSchema('value', default=7)]))
    session.schemas.save_dir(session.project.schemas_dir)
    cls = COMPONENTS.get('OwnershipSchema').cls
    before = snapshot(session)
    location = component_source(session, 'OwnershipSchema')
    assert location == source_location(session, cls)
    assert location.owner == 'User schema' and location.path is location.line is location.plugin is None
    assert 'Edit this type in Components' in location.describe() and 'current scene' in location.describe()
    assert before == snapshot(session)


@pytest.mark.parametrize('project', [False, True])
def test_loaded_plugin_class_resolves_authoritative_alias_filename_without_module_or_callbacks(tmp_path, clean_components, project):
    session, path = load_plugin(tmp_path, project=project)
    cls = COMPONENTS.get('OwnershipProbe').cls
    assert cls.__module__ == 'simworld_plugin_owned_alias' and cls.__module__ not in sys.modules
    with pytest.raises(TypeError):
        inspect.getsourcefile(cls)
    before = snapshot(session)
    component = component_source(session, 'OwnershipProbe')
    system = system_source(session, 'ownership_update')
    direct = source_location(session, cls)
    expected_owner = 'Project plugin' if project else 'External plugin'
    assert component == direct and component.owner == system.owner == expected_owner
    assert component.path == system.path == path and component.plugin == system.plugin == 'plugin:owned_alias'
    assert component.module == system.module == cls.__module__
    assert component.line is None and system.line > 0
    assert 'Systems' in component.reason and 'diagnostics' in component.reason
    assert 'source_constructs' not in session.world.resources and 'source_decisions' not in session.world.resources
    assert session.world.resources['source_loads'] == 1 and before == snapshot(session)


def test_plugin_path_outside_current_project_is_labeled_external(tmp_path, clean_components):
    session, path = load_plugin(tmp_path)
    session.project = ProjectManager.create(tmp_path / 'project')
    before = snapshot(session)
    location = component_source(session, 'OwnershipProbe')
    assert location.path == path and location.owner == 'External plugin'
    assert 'outside the current project' in location.describe()
    assert before == snapshot(session)


def test_loaded_plugin_metadata_overrides_function_filename_and_source_hint(tmp_path, clean_components):
    session, original = load_plugin(tmp_path)
    authoritative = tmp_path / 'authoritative.py'
    authoritative.write_text('raise AssertionError("viewing must never execute this file")\n')
    session.world.modules['plugin:owned_alias'].options['file'] = str(authoritative)
    before = snapshot(session)
    function = session.world._systems['ownership_update'].fn
    assert Path(function.__code__.co_filename) == original
    location = system_source(session, 'ownership_update')
    assert location.path == authoritative.resolve() and location.line is None
    assert source_location(session, function, module='plugin:owned_alias') == location
    assert before == snapshot(session)


def test_missing_plugin_file_keeps_owner_identity_and_explains_actual_location(tmp_path, clean_components):
    session, path = load_plugin(tmp_path, project=True)
    path.unlink()
    before = snapshot(session)
    for location in (component_source(session, 'OwnershipProbe'), system_source(session, 'ownership_update')):
        assert location.path is location.line is None
        assert location.owner == 'Project plugin' and location.plugin == 'plugin:owned_alias'
        assert 'missing' in location.reason.lower() and str(path) in location.reason
    assert before == snapshot(session)


def test_fresh_resolution_tracks_file_metadata_and_current_replacement_definitions(tmp_path, clean_components):
    session, original = load_plugin(tmp_path)
    original_class = COMPONENTS.get('OwnershipProbe').cls
    first = component_source(session, 'OwnershipProbe')
    replacement = tmp_path / 'replacement.py'
    replacement.write_text(PLUGIN.replace('value: float = 3', 'value: float = 11'))
    session.world.modules['plugin:owned_alias'].options['file'] = str(replacement)
    assert component_source(session, 'OwnershipProbe').path == replacement.resolve()
    session.reload_plugin('plugin:owned_alias')
    assert COMPONENTS.get('OwnershipProbe').cls is not original_class
    assert COMPONENTS.get('OwnershipProbe').fields[0].default == 11
    before = snapshot(session)
    current = component_source(session, 'OwnershipProbe')
    assert current.path == replacement.resolve() and current.path != first.path == original
    assert system_source(session, 'ownership_update').path == replacement.resolve()
    assert before == snapshot(session)


def test_unknown_removed_objects_and_uninspectable_definitions_have_useful_reasons():
    session = EditorSession(World())
    before = snapshot(session)
    for location in (component_source(session, 'Missing'), system_source(session, 'Missing'), source_location(session, len)):
        assert location.path is location.line is None and location.reason
    assert 'no longer registered' in component_source(session, 'Missing').reason
    assert 'no longer registered' in system_source(session, 'Missing').reason
    assert before == snapshot(session)


def test_arbitrary_callable_objects_are_not_inspected_or_executed():
    class CallableProbe:
        @property
        def __module__(self):
            raise AssertionError('Do not inspect an instance descriptor.')

        def __call__(self):
            raise AssertionError('Do not execute callbacks.')

    session = EditorSession(World())
    before = snapshot(session)
    location = source_location(session, CallableProbe())
    assert location.path is None and 'definition' in location.reason
    assert before == snapshot(session)
