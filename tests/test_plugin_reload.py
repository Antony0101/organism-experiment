"""Transactional replacement of plugin-owned registrations."""

import sys
import textwrap
from types import ModuleType

import pytest

from simworld import COMPONENTS, Custom, DuplicateNameError, PluginError, UnknownModuleError, World
from simworld.plugin import current_world
from simworld.registry import active_world, loading_into


def write_plugin(directory, name, source):
    path = directory / name
    path.write_text(textwrap.dedent(source), encoding="utf-8")
    return path


@pytest.mark.parametrize("name", ["toxin", "plugin:toxin"])
def test_reload_replaces_owned_registrations_and_cached_system_order(tmp_path, name):
    path = write_plugin(tmp_path, "toxin.py", '''
        from simworld import action, define_layer, on, system
        define_layer("paint", default=1)
        @system(order=0)
        def pulse(world):
            world.resources.setdefault("execution", []).append("old")
        @system
        def obsolete_system(world):
            pass
        @on("ping")
        def receive(world, event):
            world.resources["received"] = "old"
        @on("obsolete_event")
        def obsolete_handler(world, event):
            pass
        @action("answer")
        def answer(world, entity, act):
            world.resources["answer"] = "old"
        @action("obsolete_action")
        def obsolete_action(world, entity, act):
            pass
    ''')
    world = World(2, 1)
    world.load_plugins(tmp_path)

    @world.system(order=10)
    def observer(owner):
        owner.resources.setdefault("execution", []).append("observer")

    @world.on("ping")
    def external_handler(owner, event):
        owner.resources["external_handler"] = True

    unrelated_layer = world.define_layer("unrelated", default=9)
    unrelated_system = world.scheduler.get("observer")
    old_layer = world.layers["paint"]
    world.scheduler.ordered()
    path.write_text(textwrap.dedent('''
        """Replacement plugin."""
        from simworld import action, define_layer, on, system
        define_layer("paint", default=2)
        @system(order=20)
        def pulse(world):
            world.resources.setdefault("execution", []).append("new")
        @system(order=-1)
        def replacement(world):
            world.resources.setdefault("execution", []).append("replacement")
        @on("ping")
        def receive(world, event):
            world.resources["received"] = "new"
        @action("answer")
        def answer(world, entity, act):
            world.resources["answer"] = "new"
    '''), encoding="utf-8")

    assert world.reload_plugin(name) == ["pulse", "replacement"]
    assert world.scheduler._sorted is None
    assert "obsolete_system" not in world.scheduler.systems
    assert not world.events.has_handlers("obsolete_event")
    assert "obsolete_action" not in world.actions.defs
    assert world.scheduler.get("observer") is unrelated_system
    assert world.layers["unrelated"] is unrelated_layer
    assert world.layers["paint"] is not old_layer
    assert world.modules["plugin:toxin"].description == "Replacement plugin."
    assert [handler.module for handler in world.events.handlers["ping"]] == [None, "plugin:toxin"]
    world.emit("ping")
    world.act(world.spawn(), Custom("answer"))
    world.step()
    assert world.resources["execution"] == ["replacement", "observer", "new"]
    assert world.resources["received"] == "new"
    assert world.resources["answer"] == "new"
    assert world.resources["external_handler"] is True


def test_failed_reload_restores_all_registrations_layers_components_and_context(
    tmp_path, clean_components, monkeypatch,
):
    path = write_plugin(tmp_path, "toxin.py", '''
        from simworld import action, component, define_layer, on, system
        @component
        class ReloadToxin:
            amount: int = 1
        define_layer("paint", default=1)
        @system
        def pulse(world):
            world.resources["pulse"] = "old"
        @on("ping")
        def receive(world, event):
            world.resources["received"] = "old"
        @action("answer")
        def answer(world, entity, act):
            world.resources["answer"] = "old"
    ''')
    world = World(2, 1)
    world.load_plugins(tmp_path)
    layer = world.layers["paint"]
    layer.data[:] = 7
    systems_mapping = world.scheduler.systems
    systems = dict(systems_mapping)
    handlers = {event: list(definitions) for event, definitions in world.events.handlers.items()}
    actions = dict(world.actions.defs)
    layers = dict(world.layers)
    components = dict(COMPONENTS.items())
    modules = dict(world.modules)
    scheduler_seq, event_seq = world.scheduler._seq, world.events._seq
    world.scheduler.ordered()
    previous_python_module = ModuleType("simworld_plugin_toxin")
    monkeypatch.setitem(sys.modules, "simworld_plugin_toxin", previous_python_module)
    path.write_text(textwrap.dedent('''
        from simworld import action, component, define_layer, on, system
        @component
        class ReloadToxin:
            amount: int = 2
        @component
        class ReloadTemporary:
            amount: int = 3
        define_layer("paint", default=99)
        define_layer("temporary", default=99)
        @system
        def pulse(world):
            world.resources["pulse"] = "new"
        @system
        def temporary(world):
            pass
        @on("ping")
        def receive(world, event):
            world.resources["received"] = "new"
        @action("answer")
        def answer(world, entity, act):
            world.resources["answer"] = "new"
        @action("move")
        def overwrite_core_action(world, entity, act):
            pass
        def setup(world):
            raise RuntimeError("reload setup failed")
    '''), encoding="utf-8")
    outer = World()
    world._current_module = "outer_owner"
    with loading_into(outer):
        with pytest.raises(PluginError, match="reload setup failed") as error:
            world.reload_plugin("toxin")
        assert isinstance(error.value.__cause__, RuntimeError)
        assert current_world() is outer
        assert world._current_module == "outer_owner"
    assert active_world() is None
    assert sys.modules["simworld_plugin_toxin"] is previous_python_module
    assert world._systems is world.scheduler.systems is systems_mapping
    assert list(world.scheduler.systems.items()) == list(systems.items())
    assert world.events.handlers == handlers
    assert world.actions.defs == actions
    assert list(world.layers.items()) == list(layers.items())
    assert list(COMPONENTS.items()) == list(components.items())
    assert list(world.modules.items()) == list(modules.items())
    assert world.scheduler._seq == scheduler_seq and world.events._seq == event_seq
    assert world.scheduler._sorted is None
    assert (layer.data == 7).all()
    world.emit("ping")
    world.act(world.spawn(), Custom("answer"))
    world.step()
    assert world.resources["pulse"] == "old"
    assert world.resources["received"] == "old"
    assert world.resources["answer"] == "old"
    with pytest.raises(DuplicateNameError, match="already exists"):
        world.define_layer("paint")


def test_failed_reload_restores_action_definition_mutated_through_set_handler(tmp_path):
    path = write_plugin(tmp_path, "toxin.py", "")
    world = World()
    world.load_plugins(tmp_path)
    original = world.actions.get("move")
    original_values = (original.handler, original.cost, original.validate, original.module)
    path.write_text(textwrap.dedent('''
        def setup(world):
            world.actions.set_handler("move", lambda *args: None,
                                      cost=99, validate=lambda *args: False)
            raise RuntimeError("mutation failed")
    '''), encoding="utf-8")
    with pytest.raises(PluginError, match="mutation failed"):
        world.reload_plugin("toxin")
    restored = world.actions.get("move")
    assert (restored.handler, restored.cost, restored.validate, restored.module) == original_values


@pytest.mark.parametrize("failure", ["syntax", "missing", "interrupt"])
def test_early_or_control_flow_reload_failure_keeps_prior_module_and_code(tmp_path, failure):
    path = write_plugin(tmp_path, "toxin.py", '''
        from simworld import system
        @system
        def pulse(world):
            world.resources["pulse"] = "old"
    ''')
    world = World()
    world.load_plugins(tmp_path)
    module = world.modules["plugin:toxin"]
    system = world.scheduler.get("pulse")
    if failure == "missing":
        path.unlink()
    elif failure == "syntax":
        path.write_text("def broken(:\n", encoding="utf-8")
    else:
        path.write_text("raise KeyboardInterrupt('interrupted')\n", encoding="utf-8")
    exception = KeyboardInterrupt if failure == "interrupt" else PluginError
    with pytest.raises(exception):
        world.reload_plugin("toxin")
    assert world.modules["plugin:toxin"] is module
    assert world.scheduler.get("pulse") is system
    assert active_world() is None and world._current_module is None
    world.step()
    assert world.resources["pulse"] == "old"


def test_reloading_a_symlink_uses_the_loaded_identity_not_the_resolved_stem(tmp_path):
    directory = tmp_path / "plugins"
    directory.mkdir()
    source = write_plugin(tmp_path, "source.py", '''
        from simworld import system
        @system
        def pulse(world):
            world.resources["identity"] = __name__
    ''')
    (directory / "alias.py").symlink_to(source)
    world = World()
    world.load_plugins(directory)
    assert world.module_options("plugin:alias")["file"] == str(source.resolve())
    assert world.reload_plugin("alias") == ["pulse"]
    assert world.plugin_names() == ["plugin:alias"]
    assert world.scheduler.get("pulse").module == "plugin:alias"
    world.step()
    assert world.resources["identity"] == "simworld_plugin_alias"


def test_unknown_plugin_reload_has_no_registration_side_effects(tmp_path):
    world = World()
    world.scheduler.ordered()
    original_cache = world.scheduler._sorted
    with pytest.raises(UnknownModuleError, match="plugin:missing"):
        world.reload_plugin("missing")
    assert world.scheduler._sorted is original_cache
    assert list(world.modules) == ["core"]
