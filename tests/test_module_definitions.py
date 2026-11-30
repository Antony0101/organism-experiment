"""Module definitions resolve independently of any world's loaded state."""

import pytest

from simworld.errors import ConfigError, UnknownModuleError


@pytest.fixture
def registry():
    from simworld.modules.base import MODULES
    before = dict(MODULES.items())
    yield MODULES
    for name in MODULES.names():
        MODULES.unregister(name)
    for name, value in before.items():
        MODULES.register(name, value)


def test_module_classes_instances_and_names_resolve(registry):
    from simworld.modules.base import Module, register_module, resolve_module

    class Example(Module):
        name = 'example'
        requires = ('terrain',)
        description = 'An example extension.'

        def setup(self, world, **options):
            world.update(options)

    instance = Example()
    register_module(Example)
    assert isinstance(resolve_module('example'), Example)
    assert isinstance(resolve_module(Example), Example)
    assert resolve_module(instance) is instance
    assert resolve_module('example').requires == ('terrain',)
    register_module(instance)
    assert resolve_module('example') is instance


def test_function_module_decorator_preserves_function_and_passes_options(registry):
    from simworld.modules.base import FunctionModule, module, resolve_module

    @module('grow', requires=('terrain',), description='Grow a field.')
    def setup(world, rate=1):
        world['rate'] = rate

    assert callable(setup)
    resolved = resolve_module('grow')
    assert isinstance(resolved, FunctionModule)
    assert resolved.requires == ('terrain',) and resolved.description == 'Grow a field.'
    world = {}
    resolved.setup(world, rate=3)
    assert world == {'rate': 3}


def test_module_state_defaults_and_unknown_or_invalid_modules(registry):
    from simworld.modules.base import ModuleState, resolve_module
    state = ModuleState('demo', {'rate': 1})
    assert state.enabled and not state.builtin and state.description == ''
    with pytest.raises(UnknownModuleError, match='demo|Known'):
        resolve_module('unknown')
    with pytest.raises(ConfigError):
        resolve_module(42)
