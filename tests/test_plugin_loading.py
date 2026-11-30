"""Plugin source discovery, registration ownership and fresh execution."""

import os
import py_compile
import sys
import textwrap
from types import ModuleType

import pytest

from simworld import COMPONENTS, PluginError, World
from simworld.plugin import current_world
from simworld.registry import active_world, loading_into


def write_plugin(directory, name, source):
    path = directory / name
    path.write_text(textwrap.dedent(source), encoding="utf-8")
    return path


def test_toxin_source_registers_components_fields_systems_and_setup(tmp_path, clean_components):
    path = write_plugin(tmp_path, "toxin.py", '''
        from __future__ import annotations
        import sys
        from typing import ClassVar
        import simworld as sw
        from simworld.plugin import current_world

        assert sys.modules[__name__].__dict__ is globals()

        @sw.component
        class LoaderToxin:
            kind: ClassVar[str] = "toxin"
            resistance: float = sw.prop(0.25, min=0, max=1)

        sw.define_field("toxin", initial=2, max=10, decay=0.1)

        @sw.system(stage="update", order=5)
        def apply_toxin(world):
            for entity, position, toxin in world.query("Position", "LoaderToxin"):
                dose = world.layers["toxin"].get(position)
                world.add_energy(entity, -dose * (1 - toxin.resistance) * world.dt)

        def setup(world):
            assert current_world() is world
            assert "toxin" in world.layers and "LoaderToxin" in sw.COMPONENTS
            sw.define_prefab("victim", {"Position": {}, "Energy": {"value": 10}, "LoaderToxin": {}})
            world.resources["plugin_identity"] = (__name__, __file__)

            @world.system(stage="late")
            def setup_system(owner):
                owner.resources["setup_ran"] = True
    ''')
    world = World(3, 2)
    assert world.load_plugins(tmp_path) == ["plugin:toxin"]
    entity = world.spawn_prefab("victim")
    world.step()
    assert world.get_energy(entity) == 8.5
    assert world.resources["setup_ran"] is True
    assert world.resources["plugin_identity"] == ("simworld_plugin_toxin", str(path.resolve()))
    info = COMPONENTS.get("LoaderToxin")
    assert [field.name for field in info.fields] == ["resistance"]
    assert world.scheduler.get("apply_toxin").module == "plugin:toxin"
    assert world.scheduler.get("setup_system").module == "plugin:toxin"
    assert world.module_options("plugin:toxin") == {"file": str(path.resolve())}
    assert "simworld_plugin_toxin" not in sys.modules
    assert active_world() is None and world._current_module is None


def test_sorted_direct_python_files_only_and_setup_is_optional(tmp_path):
    source = '''
        from simworld.plugin import current_world
        current_world().resources.setdefault("load_order", []).append(__name__)
    '''
    write_plugin(tmp_path, "zeta.py", source)
    write_plugin(tmp_path, "alpha.py", source)
    write_plugin(tmp_path, "_disabled.py", 'raise AssertionError("underscore file executed")')
    write_plugin(tmp_path, "ignored.txt", 'raise AssertionError("non-Python file executed")')
    (tmp_path / "fake.py").mkdir()
    nested = tmp_path / "nested"
    nested.mkdir()
    write_plugin(nested, "hidden.py", 'raise AssertionError("nested file executed")')
    world = World()
    assert world.load_plugins(str(tmp_path)) == ["plugin:alpha", "plugin:zeta"]
    assert world.resources["load_order"] == ["simworld_plugin_alpha", "simworld_plugin_zeta"]


def test_empty_directory_has_no_plugins_or_registration_side_effects(tmp_path):
    world = World()
    modules = list(world.modules)
    systems = list(world.scheduler.systems)
    assert world.load_plugins(tmp_path) == []
    assert list(world.modules) == modules and list(world.scheduler.systems) == systems


@pytest.mark.parametrize("kind", ["missing", "ordinary_file"])
def test_invalid_directories_raise_plugin_error_with_path(tmp_path, kind):
    path = tmp_path / kind
    if kind == "ordinary_file":
        path.write_text("not a directory")
    world = World()
    with pytest.raises(PluginError, match="directory") as error:
        world.load_plugins(path)
    assert str(path) in str(error.value)
    assert list(world.modules) == ["core"]


def test_same_size_same_mtime_edits_ignore_preexisting_timestamp_bytecode(tmp_path):
    old = 'def setup(world):\n    world.resources["version"] = 1\n'
    new = old.replace("= 1", "= 2")
    assert len(old.encode()) == len(new.encode())
    path = write_plugin(tmp_path, "versioned.py", old)
    py_compile.compile(str(path), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
    before = path.stat()
    first = World()
    first.load_plugins(tmp_path)
    assert first.resources["version"] == 1
    path.write_text(new, encoding="utf-8")
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.stat().st_size == before.st_size
    assert path.stat().st_mtime_ns == before.st_mtime_ns
    second = World()
    second.load_plugins(tmp_path)
    assert second.resources["version"] == 2


@pytest.mark.parametrize("previous_kind", ["absent", "module", "none"])
def test_temporary_python_module_restores_preexisting_entries(tmp_path, monkeypatch, previous_kind):
    name = "simworld_plugin_identity"
    previous = ModuleType(name) if previous_kind == "module" else None
    if previous_kind == "absent":
        monkeypatch.delitem(sys.modules, name, raising=False)
    else:
        monkeypatch.setitem(sys.modules, name, previous)
    write_plugin(tmp_path, "identity.py", '''
        import sys
        assert sys.modules[__name__].__dict__ is globals()
        def setup(world: object):
            world.resources["own_annotations"] = setup.__annotations__["world"] is object
    ''')
    world = World()
    world.load_plugins(tmp_path)
    assert world.resources["own_annotations"] is True
    if previous_kind == "absent":
        assert name not in sys.modules
    else:
        assert sys.modules[name] is previous


def test_plugin_event_and_action_registrations_inherit_ownership(tmp_path):
    write_plugin(tmp_path, "signals.py", '''
        from simworld import action, on
        @on("ping")
        def receive(world, event):
            world.resources["signal"] = event.value
        @action("plugin_signal")
        def signal(world, entity, act):
            world.emit("ping", value=act.value)
    ''')
    from simworld import Custom

    world = World()
    world.load_plugins(tmp_path)
    assert world.events.handlers["ping"][0].module == "plugin:signals"
    assert world.actions.get("plugin_signal").module == "plugin:signals"
    world.act(world.spawn(), Custom("plugin_signal", value=7))
    world.step()
    assert world.resources["signal"] == 7


def test_failed_execution_restores_outer_loading_context_and_python_module(tmp_path, monkeypatch):
    name = "simworld_plugin_failing"
    previous = ModuleType(name)
    monkeypatch.setitem(sys.modules, name, previous)
    write_plugin(tmp_path, "failing.py", '''
        def setup(world):
            raise RuntimeError("setup failed")
    ''')
    outer, inner = World(), World()
    inner._current_module = "outer_owner"
    with loading_into(outer):
        with pytest.raises(PluginError, match="setup failed") as error:
            inner.load_plugins(tmp_path)
        assert isinstance(error.value.__cause__, RuntimeError)
        assert current_world() is outer
        assert inner._current_module == "outer_owner"
        assert "plugin:failing" not in inner.modules
        assert sys.modules[name] is previous
    assert active_world() is None


def test_loading_an_existing_plugin_is_not_an_implicit_reload(tmp_path):
    path = write_plugin(tmp_path, "once.py", '''
        from simworld import define_layer
        define_layer("paint", default=1)
    ''')
    world = World(2, 1)
    assert world.load_plugins(tmp_path) == ["plugin:once"]
    layer = world.layers["paint"]
    layer.data[:] = 3
    path.write_text('raise AssertionError("unexpected re-execution")\n')
    assert world.load_plugins(tmp_path) == ["plugin:once"]
    assert world.layers["paint"] is layer
    assert (layer.data == 3).all()


def test_symlinked_source_keeps_the_discovered_filename_as_plugin_identity(tmp_path):
    source = write_plugin(tmp_path, 'source.py', '''
        from simworld.plugin import current_world
        world = current_world()
        world.resources.setdefault("identities", []).append((__name__, world._current_module))
    ''')
    (tmp_path / 'alias.py').symlink_to(source)
    world = World()
    assert world.load_plugins(tmp_path) == ['plugin:alias', 'plugin:source']
    assert world.resources['identities'] == [
        ('simworld_plugin_alias', 'plugin:alias'),
        ('simworld_plugin_source', 'plugin:source'),
    ]
