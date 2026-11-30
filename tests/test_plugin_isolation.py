"""Per-world plugin state, discoverable metadata and contextual failure causes."""
import sys

import pytest

from simworld import COMPONENTS, PluginError, World
from simworld.registry import active_world
from tests.test_plugin_loading import write_plugin


def test_plugin_metadata_tracks_directories_names_and_docstring(tmp_path):
    path = write_plugin(tmp_path, 'metadata.py', '''
        """A useful plugin.

        More details stay in the Python source.
        """
    ''')
    world = World()
    assert world.plugin_dirs == [] and world.plugin_names() == []
    world.load_plugins(tmp_path)
    assert world.plugin_dirs == [str(tmp_path)]
    assert world.plugin_names() == ['plugin:metadata']
    state = world.modules['plugin:metadata']
    assert state.description == 'A useful plugin.' and not state.builtin
    assert state.options == {'file': str(path.resolve())}
    world.load_plugins(tmp_path)
    assert world.plugin_dirs == [str(tmp_path)]
    assert world.plugin_names() == ['plugin:metadata']
    assert world.describe_data()['modules'][-1]['description'] == 'A useful plugin.'


def test_plugin_layers_registrations_and_flags_are_per_world_components_are_global(tmp_path, clean_components):
    write_plugin(tmp_path, 'isolated.py', '''
        from simworld import component, define_layer, system, on, action
        @component
        class IsolationValue:
            value: int = 1
        define_layer('shared_name', default=1)
        @system
        def isolated_system(world):
            world.layers['shared_name'].data += 1
        @on('ping')
        def receive(world, event):
            world.resources['pings'] = world.resources.get('pings', 0) + 1
        @action('isolation_action')
        def apply(world, entity, act):
            world.resources['actions'] = world.resources.get('actions', 0) + 1
    ''')
    from simworld import Custom
    a, b = World(2, 1), World(2, 1)
    a.load_plugins(tmp_path)
    old_cls = COMPONENTS.get('IsolationValue').cls
    entity = a.spawn(old_cls(4))
    b.load_plugins(tmp_path)
    assert COMPONENTS.get('IsolationValue').cls is not old_cls
    assert a.get(entity, 'IsolationValue').value == 4
    a.disable_module('plugin:isolated')
    a.layers['shared_name'].data[:] = 9
    for world in (a, b):
        world.emit('ping')
        world.act(world.spawn(), Custom('isolation_action'))
        world.step()
    assert (a.layers['shared_name'].data == 9).all()
    assert (b.layers['shared_name'].data == 2).all()
    assert 'pings' not in a.resources and 'actions' not in a.resources
    assert b.resources['pings'] == b.resources['actions'] == 1
    a.disable_system('isolated_system')
    assert b.scheduler.get('isolated_system').enabled


@pytest.mark.parametrize('source,cause', [
    ('not valid Python !', SyntaxError),
    ('raise ValueError("top-level failure")', ValueError),
    ('def setup(world):\n    raise RuntimeError("setup failure")\n', RuntimeError),
])
def test_plugin_execution_errors_include_source_and_chain_original_cause(tmp_path, source, cause):
    path = write_plugin(tmp_path, 'broken.py', source)
    world = World()
    with pytest.raises(PluginError, match='broken.py') as error:
        world.load_plugins(tmp_path)
    assert isinstance(error.value.__cause__, cause)
    assert 'plugin:broken' not in world.modules
    assert active_world() is None and world._current_module is None
    assert 'simworld_plugin_broken' not in sys.modules
    path.write_text('def setup(world):\n    world.resources["recovered"] = True\n')
    world.load_plugins(tmp_path)
    assert world.resources['recovered']


def test_invalid_directory_does_not_add_plugin_tracking(tmp_path):
    world = World()
    with pytest.raises(PluginError):
        world.load_plugins(tmp_path/'absent')
    assert world.plugin_dirs == []
