"""Per-world loading, dependency order, context ownership and enablement."""

import pytest

from simworld import Custom, World, action, module, on, system
from simworld.errors import ConfigError, UnknownModuleError
from simworld.modules.base import MODULES
from simworld.registry import active_world


@pytest.fixture(autouse=True)
def restore_modules():
    before = dict(MODULES.items())
    yield
    for name in MODULES.names():
        MODULES.unregister(name)
    for name, value in before.items():
        MODULES.register(name, value)


def test_dependencies_load_first_options_are_owned_and_repeated_use_keeps_them():
    order = []

    @module('test_dependency')
    def dependency(world):
        order.append('dependency')

    @module('test_extension', requires=('test_dependency',), description='An extension')
    def extension(world, values):
        assert active_world() is world
        order.append(('extension', list(values)))

    options = [1]
    first, second = World(), World()
    assert first.use('test_extension', values=options) is first
    options.append(2)
    first.use('test_extension', values=[99])
    assert order == ['dependency', ('extension', [1])]
    assert first.module_options('test_extension') == {'values': [1]}
    first.module_options('test_extension')['values'].append(3)
    assert first.modules['test_extension'].options == {'values': [1, 3]}
    assert 'test_extension' not in second.modules
    assert first.modules['test_extension'].description == 'An extension'


def test_loading_tags_and_disabling_gates_systems_handlers_and_actions():
    @module('test_owned')
    def setup(world):
        @system(stage='update')
        def owned_system(world):
            world.resources['system_calls'] = world.resources.get('system_calls', 0) + 1

        @on('ping')
        def owned_handler(world, event):
            world.resources['handler_calls'] = world.resources.get('handler_calls', 0) + 1

        @action('owned_action')
        def owned_action(world, entity, request):
            world.resources['action_calls'] = world.resources.get('action_calls', 0) + 1

    world = World(modules=('test_owned',))
    entity = world.spawn()
    assert world.scheduler.get('owned_system').module == 'test_owned'
    assert world.events.handlers['ping'][0].module == 'test_owned'
    assert world.actions.get('owned_action').module == 'test_owned'
    assert world.modules['core'].builtin and world.module_enabled('core')
    for enabled in (False, True):
        world.enable_module('test_owned', enabled)
        world.emit('ping')
        world.act(entity, Custom('owned_action'))
        world.step()
        expected = int(enabled)
        assert [world.resources.get(name, 0) for name in ('system_calls', 'handler_calls', 'action_calls')] == [expected] * 3
    world.disable_module('test_owned')
    assert not world.module_enabled('test_owned')
    assert world.actions.rejected[('owned_action', "module 'test_owned' disabled")] == 1


def test_failed_setup_removes_state_and_restores_nested_context_for_retry():
    attempts = []

    @module('test_retry')
    def retry(world):
        attempts.append(1)
        if len(attempts) == 1:
            raise ValueError('setup failed')

    world = World()
    with pytest.raises(ValueError, match='setup failed'):
        world.use('test_retry')
    assert 'test_retry' not in world.modules
    assert world._current_module is None and active_world() is None
    world.use('test_retry')
    assert world.module_enabled('test_retry') and len(attempts) == 2


def test_nested_loading_restores_parent_ownership_and_dependency_cycles_are_clear():
    @module('test_child')
    def child(world):
        assert world._current_module == 'test_child'

    @module('test_parent')
    def parent(world):
        world.use('test_child')
        assert world._current_module == 'test_parent' and active_world() is world

    world = World()
    world.use('test_parent')
    assert world._current_module is None
    module('cycle_a', requires=('cycle_b',))(lambda world: None)
    module('cycle_b', requires=('cycle_a',))(lambda world: None)
    with pytest.raises(ConfigError, match='cycl|Cycl'):
        world.use('cycle_a')
    assert not world._loading_modules
    with pytest.raises(UnknownModuleError):
        world.module_options('missing')
    with pytest.raises(UnknownModuleError):
        world.disable_module('missing')


def test_constructor_accepts_module_class_instance_and_option_pairs():
    from simworld import Module

    class Example(Module):
        name = 'constructor_example'

        def setup(self, world, amount=1):
            world.resources['amount'] = amount

    assert World(modules=(Example,)).resources['amount'] == 1
    assert World(modules=((Example(), {'amount': 3}),)).resources['amount'] == 3
