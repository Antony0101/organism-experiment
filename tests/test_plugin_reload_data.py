"""Live component data, painted layers and user settings survive plugin reload."""

import textwrap

import numpy as np
import pytest

from simworld import COMPONENTS, PluginError, Position, World


def write_plugin(directory, source):
    path = directory / "toxin.py"
    path.write_text(textwrap.dedent(source), encoding="utf-8")
    return path


@pytest.mark.parametrize("frozen", [False, True])
def test_reload_migrates_shared_fields_defaults_and_non_init_fields_without_reordering(
    tmp_path, clean_components, frozen,
):
    path = write_plugin(tmp_path, f'''
        from dataclasses import dataclass
        from simworld import component, prop
        @component
        @dataclass(frozen={frozen!r}, slots=True)
        class LiveToxin:
            amount: int = 1
            labels: list = prop(default_factory=list)
            removed: int = 7
            cached: int = prop(5, init=False)
    ''')
    world = World()
    world.load_plugins(tmp_path)
    old_class = COMPONENTS.get("LiveToxin").cls
    first = world.spawn(Position(1, 2), old_class(amount=12, labels=["first"]))
    second = world.spawn(old_class(amount=19, labels=["second"]))
    old_first = world.get(first, "LiveToxin")
    object.__setattr__(old_first, "cached", 17)
    position = world.get(first, Position)
    store = world._store("LiveToxin")
    store_order = {name: list(values) for name, values in world._stores.items()}
    allocator = world._alloc.to_dict()
    path.write_text(textwrap.dedent(f'''
        from dataclasses import dataclass
        from simworld import component, prop
        @component
        @dataclass(frozen={frozen!r}, slots=True)
        class LiveToxin:
            amount: int = 99
            labels: list = prop(default_factory=list)
            added: str = "new"
            fresh: list = prop(default_factory=list)
            cached: int = prop(0, init=False)
            initialized: int = prop(33, init=False)
    '''), encoding="utf-8")

    assert world.reload_plugin("toxin") == []
    new_class = COMPONENTS.get("LiveToxin").cls
    migrated_first = world.get(first, "LiveToxin")
    migrated_second = world.get(second, "LiveToxin")
    assert new_class is not old_class
    assert type(migrated_first) is type(migrated_second) is new_class
    assert migrated_first is not old_first
    assert migrated_first.amount == 12 and migrated_second.amount == 19
    assert migrated_first.labels == ["first"] and migrated_second.labels == ["second"]
    assert migrated_first.labels is not old_first.labels
    assert migrated_first.added == migrated_second.added == "new"
    assert migrated_first.fresh == migrated_second.fresh == []
    assert migrated_first.fresh is not migrated_second.fresh
    assert migrated_first.cached == 17 and migrated_second.cached == 5
    assert migrated_first.initialized == migrated_second.initialized == 33
    assert not hasattr(migrated_first, "removed")
    assert world.get(first, Position) is position
    assert world._store("LiveToxin") is store
    assert {name: list(values) for name, values in world._stores.items()} == store_order
    assert world._alloc.to_dict() == allocator


def test_reload_reads_shared_fields_from_instances_when_another_world_replaced_metadata(
    tmp_path, clean_components,
):
    path = write_plugin(tmp_path, '''
        from simworld import component
        @component
        class LiveToxin:
            amount: int = 1
    ''')
    world = World()
    world.load_plugins(tmp_path)
    entity = world.spawn(COMPONENTS.get("LiveToxin").cls(amount=23))
    path.write_text(textwrap.dedent('''
        from simworld import component
        @component
        class LiveToxin:
            other_world_field: str = "second"
    '''), encoding="utf-8")
    other = World()
    other.load_plugins(tmp_path)
    other_entity = other.spawn(COMPONENTS.get("LiveToxin").cls())
    other_component = other.get(other_entity, "LiveToxin")
    assert [field.name for field in COMPONENTS.get("LiveToxin").fields] == ["other_world_field"]
    path.write_text(textwrap.dedent('''
        from simworld import component
        @component
        class LiveToxin:
            amount: int = 99
            added: str = "new"
    '''), encoding="utf-8")

    world.reload_plugin("toxin")
    assert world.get(entity, "LiveToxin").amount == 23
    assert world.get(entity, "LiveToxin").added == "new"
    assert other.get(other_entity, "LiveToxin") is other_component


def test_reload_preserves_enabled_flags_and_only_edited_orders(tmp_path):
    path = write_plugin(tmp_path, '''
        from simworld import system
        @system(order=5)
        def edited(world):
            world.resources.setdefault("execution", []).append("edited")
        @system(order=10)
        def declared(world):
            world.resources.setdefault("execution", []).append("declared")
        @system(order=15)
        def disabled(world):
            world.resources.setdefault("execution", []).append("disabled")
    ''')
    world = World()
    world.load_plugins(tmp_path)
    world.disable_module("plugin:toxin")
    world.disable_system("disabled")
    world.scheduler.get("edited").order = 99
    world.scheduler.ordered()
    path.write_text(textwrap.dedent('''
        from simworld import system
        @system(order=7)
        def edited(world):
            world.resources.setdefault("execution", []).append("edited")
        @system(order=20)
        def declared(world):
            world.resources.setdefault("execution", []).append("declared")
        @system(order=30)
        def disabled(world):
            world.resources.setdefault("execution", []).append("disabled")
        @system(order=1)
        def new_system(world):
            world.resources.setdefault("execution", []).append("new")
    '''), encoding="utf-8")

    world.reload_plugin("plugin:toxin")
    assert world.module_enabled("plugin:toxin") is False
    edited = world.scheduler.get("edited")
    assert edited.order == 99 and edited.base_order == 7
    declared = world.scheduler.get("declared")
    assert declared.order == declared.base_order == 20
    assert world.scheduler.get("disabled").enabled is False
    assert world.scheduler.get("new_system").enabled is True
    assert world.scheduler._sorted is None
    world.step()
    assert "execution" not in world.resources
    world.enable_module("plugin:toxin")
    world.step()
    assert world.resources["execution"] == ["new", "declared", "edited"]


@pytest.mark.parametrize("change", ["compatible", "dtype", "shape", "grid_shape"])
def test_reload_keeps_compatible_painted_arrays_with_new_metadata(tmp_path, change):
    path = write_plugin(tmp_path, '''
        from simworld import define_layer
        define_layer("paint", dtype="float64", default=1, shape=(2,),
                     color=(1, 2, 3), tooltip="old", author="old")
    ''')
    world = World(2, 1)
    world.load_plugins(tmp_path)
    old_layer = world.layers["paint"]
    array = old_layer.data
    array[:] = [[[3, 4], [5, 6]]]
    dtype = "float32" if change == "dtype" else "float64"
    shape = (3,) if change == "shape" else (2,)
    if change == "grid_shape":
        world.settings.width = 3
    path.write_text(textwrap.dedent(f'''
        from simworld import define_layer
        define_layer("paint", dtype={dtype!r}, default=2, shape={shape!r},
                     min=0, max=4, decay=0.1, diffusion=0.2,
                     color=(7, 8, 9), tooltip="new", kind="field", author="new")
    '''), encoding="utf-8")

    world.reload_plugin("toxin")
    layer = world.layers["paint"]
    assert layer is not old_layer
    assert layer.default == 2 and layer.min == 0 and layer.max == 4
    assert layer.decay_rate == 0.1 and layer.diffusion_rate == 0.2
    assert layer.color == (7, 8, 9) and layer.tooltip == "new"
    assert layer.kind == "field" and layer.props == {"author": "new"}
    if change == "compatible":
        assert layer.data is array
        np.testing.assert_array_equal(layer.data, [[[3, 4], [5, 6]]])
    else:
        assert layer.data is not array
        assert layer.data.dtype == np.dtype(dtype)
        assert layer.data.shape == (1, world.width) + shape
        assert (layer.data == 2).all()
    np.testing.assert_array_equal(array, [[[3, 4], [5, 6]]])


def test_failed_migration_leaves_all_stores_and_mutable_shared_values_unchanged(
    tmp_path, clean_components,
):
    path = write_plugin(tmp_path, '''
        from simworld import component, define_layer, prop, system
        @component
        class MigrationFirst:
            values: list = prop(default_factory=list)
        @component
        class MigrationSecond:
            value: int = 1
        define_layer("paint", default=1)
        @system(order=5)
        def pulse(world):
            world.resources["pulse"] = "old"
    ''')
    world = World(2, 1)
    world.load_plugins(tmp_path)
    first_class = COMPONENTS.get("MigrationFirst").cls
    second_class = COMPONENTS.get("MigrationSecond").cls
    first = world.spawn(first_class(values=[1]), second_class(value=17))
    second = world.spawn(first_class(values=[2]))
    original_components = dict(COMPONENTS.items())
    original_stores = {name: dict(store) for name, store in world._stores.items()}
    original_layers = dict(world.layers)
    original_module = world.modules["plugin:toxin"]
    original_system = world.scheduler.get("pulse")
    layer = world.layers["paint"]
    layer.data[:] = 7
    path.write_text(textwrap.dedent('''
        from simworld import component, define_layer, prop, system
        @component
        class MigrationFirst:
            values: list = prop(default_factory=list)
            added: str = "new"
            def __post_init__(self):
                self.values.append(99)
        @component
        class MigrationSecond:
            required: str
            value: int = 9
        define_layer("paint", default=9)
        @system(order=10)
        def pulse(world):
            world.resources["pulse"] = "new"
    '''), encoding="utf-8")

    with pytest.raises(PluginError, match="MigrationSecond") as error:
        world.reload_plugin("toxin")
    assert isinstance(error.value.__cause__, TypeError)
    assert dict(COMPONENTS.items()) == original_components
    assert world.modules["plugin:toxin"] is original_module
    assert world.scheduler.get("pulse") is original_system
    assert list(world.layers.items()) == list(original_layers.items())
    assert (layer.data == 7).all()
    assert list(world._stores) == list(original_stores)
    for name, originals in original_stores.items():
        assert list(world._stores[name]) == list(originals)
        assert all(world._stores[name][entity] is instance for entity, instance in originals.items())
    assert world.get(first, "MigrationFirst").values == [1]
    assert world.get(second, "MigrationFirst").values == [2]
    assert world.get(first, "MigrationSecond").value == 17
    world.step()
    assert world.resources["pulse"] == "old"
