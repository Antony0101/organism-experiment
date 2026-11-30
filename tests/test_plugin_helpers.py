"""Definition helpers target the active world and respect loading-context lifetime."""

import numpy as np
import pytest

import simworld as sw
from simworld import ConfigError, DuplicateNameError, PluginError, Position, World
from simworld.modules.base import Module
from simworld.registry import active_world, loading_into


@pytest.mark.parametrize("name,args", [
    ("current_world", ()),
    ("define_terrain", ("land", 0)),
    ("define_layer", ("heat",)),
    ("define_field", ("food",)),
    ("define_prefab", ("walker", {"Position": {}})),
])
def test_helpers_outside_loading_context_raise_with_direct_world_guidance(name, args):
    from simworld import plugin

    assert active_world() is None
    with pytest.raises(PluginError, match=r"world\.define_"):
        getattr(plugin, name)(*args)
    assert active_world() is None


def test_helpers_forward_arguments_metadata_and_return_values_to_the_active_world():
    from simworld import plugin

    world = World(4, 3)
    with loading_into(world):
        assert plugin.current_world() is world
        terrain = plugin.define_terrain("marsh", 4, 2.5, True, (20, 30, 40),
                                        fertility=1.4, char=":")
        wind = plugin.define_layer("wind", np.float32, 0, shape=(2,), min=-2, max=2,
                                   decay=0.1, diffusion=0.05, tooltip="velocity", unit="m/s")
        food = plugin.define_field("food", initial=1, max=3, regrow=0.02,
                                   regrow_by="fertility", diffuse_on=["marsh"])
        result = plugin.define_prefab("walker", {"Position": {"x": 1.5, "y": 2.5}})
    assert terrain is world.terrains.get("marsh")
    assert (terrain.move_cost, terrain.color, terrain.props) == (
        2.5, (20, 30, 40), {"fertility": 1.4, "char": ":"},
    )
    assert wind is world.layers["wind"] and food is world.layers["food"]
    assert wind.data.dtype == np.float32 and wind.data.shape == (3, 4, 2)
    assert (wind.min, wind.max, wind.decay_rate, wind.diffusion_rate) == (-2, 2, 0.1, 0.05)
    assert wind.props == {"unit": "m/s"} and wind.tooltip == "velocity"
    assert food.kind == "field" and np.all(food.data == 1)
    assert food.props == {"regrow": 0.02, "regrow_by": "fertility", "diffuse_on": ["marsh"]}
    assert result is None  # World.define_prefab has no return value.
    entity = world.spawn_prefab("walker")
    assert world.get(entity, Position) == Position(1.5, 2.5)


def test_nested_contexts_route_to_the_inner_world_and_restore_the_outer_world():
    from simworld import plugin

    outer, inner = World(2, 1), World(3, 2)
    with loading_into(outer):
        first = plugin.define_field("signal", initial=1)
        with loading_into(inner):
            assert plugin.current_world() is inner
            second = plugin.define_field("signal", initial=2)
        assert plugin.current_world() is outer
        plugin.define_layer("outer_only")
    assert first.data.shape == (1, 2) and np.all(first.data == 1)
    assert second.data.shape == (2, 3) and np.all(second.data == 2)
    assert "outer_only" not in inner.layers
    assert active_world() is None


def test_nested_failure_restores_context_without_rolling_back_completed_definitions():
    from simworld import plugin

    outer, inner = World(), World()
    with pytest.raises(RuntimeError, match="outer failure"):
        with loading_into(outer):
            with pytest.raises(ConfigError, match="needs max"):
                with loading_into(inner):
                    plugin.define_layer("retained")
                    plugin.define_field("invalid", regrow=0.1)
            assert plugin.current_world() is outer
            plugin.define_layer("outer_after_failure")
            raise RuntimeError("outer failure")
    assert "retained" in inner.layers and "invalid" not in inner.layers
    assert "outer_after_failure" in outer.layers
    assert active_world() is None
    with pytest.raises(PluginError):
        plugin.current_world()


def test_layer_replacement_and_validation_keep_world_semantics():
    from simworld import plugin

    world = World(2, 1)
    with loading_into(world):
        original = plugin.define_layer("signal", default=1)
        with pytest.raises(DuplicateNameError):
            plugin.define_layer("signal", default=2)
        assert plugin.current_world() is world
        replacement = plugin.define_layer("signal", default=2, replace=True)
    assert replacement is world.layers["signal"] and replacement is not original
    assert np.all(original.data == 1) and np.all(replacement.data == 2)


def test_world_use_exposes_the_same_context_to_setup_helpers():
    from simworld import plugin

    class HelperModule(Module):
        name = "helper_module"

        def setup(self, world, initial=0):
            assert plugin.current_world() is world
            plugin.define_field("signal", initial=initial)

    world = World()
    world.use(HelperModule, initial=3)
    assert np.all(world.layers["signal"].data == 3)
    assert active_world() is None
    assert world._current_module is None


def test_package_root_exports_the_four_public_definition_helpers():
    from simworld import plugin

    for name in ("define_terrain", "define_layer", "define_field", "define_prefab"):
        assert getattr(sw, name) is getattr(plugin, name)
        assert name in sw.__all__
