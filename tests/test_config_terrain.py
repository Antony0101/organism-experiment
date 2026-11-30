"""Ordered seeded terrain recipes and strictly bounded rectangle painting."""

from copy import deepcopy

import numpy as np
import pytest

from simworld import World
from simworld.config import world_from_config
from simworld.errors import ConfigError, UnknownTerrainError
from simworld import worldgen


def terrain_recipe(initialization, width=7, height=3):
    return {
        "terrain_init": initialization,
        "terrains": [
            {"name": "land", "id": 0},
            {"name": "water", "id": 2},
            {"name": "mud", "id": 5},
        ],
        "width": width, "height": height, "seed": 31, "modules": [],
    }


def test_full_initialization_matches_manual_sequence_and_next_rng_despite_key_order():
    initialization = {
        "rects": [{"terrain": "land", "x": 1, "y": 1, "w": 2, "h": 1},
                  {"terrain": 5, "x": 2, "y": 0, "w": 1, "h": 3}],
        "blobs": [{"terrain": "water", "count": 2, "radius": [0.5, 2]},
                  {"terrain": 5, "count": 1, "radius": [1, 3]}],
        "noise": {"octaves": 2, "scale": 2, "bands": [["water", .3], ["mud", .7], [0, 1]]},
        "fill": "land",
    }
    recipe = terrain_recipe(initialization)
    before = deepcopy(recipe)
    actual = world_from_config(recipe)
    reordered = world_from_config({**recipe, "terrain_init": dict(reversed(initialization.items()))})
    manual = World(7, 3, seed=31)
    for definition in recipe["terrains"]:
        manual.define_terrain(**definition)
    manual.fill_terrain("land")
    worldgen.terrain_from_noise(manual, [["water", .3], ["mud", .7], [0, 1]], scale=2, octaves=2)
    worldgen.paint_blobs(manual, "water", 2, radius=[.5, 2])
    worldgen.paint_blobs(manual, 5, 1, radius=[1, 3])
    manual.layers["terrain"].data[1:2, 1:3] = 0
    manual.layers["terrain"].data[0:3, 2:3] = 5
    np.testing.assert_array_equal(actual.layers["terrain"].data, manual.layers["terrain"].data)
    np.testing.assert_array_equal(reordered.layers["terrain"].data, manual.layers["terrain"].data)
    expected_next = manual.rng.random(12)
    np.testing.assert_array_equal(actual.rng.random(12), expected_next)
    np.testing.assert_array_equal(reordered.rng.random(12), expected_next)
    assert recipe == before


def test_noise_and_blob_defaults_match_existing_worldgen_apis():
    recipe = terrain_recipe({"blobs": [{"terrain": "mud", "count": 1}],
                             "noise": {"bands": [["water", .5], ["land", 1]]}})
    actual = world_from_config(recipe)
    manual = World(7, 3, seed=31)
    for definition in recipe["terrains"]:
        manual.define_terrain(**definition)
    worldgen.terrain_from_noise(manual, [["water", .5], ["land", 1]])
    worldgen.paint_blobs(manual, "mud", 1)
    np.testing.assert_array_equal(actual.layers["terrain"].data, manual.layers["terrain"].data)
    np.testing.assert_array_equal(actual.rng.random(8), manual.rng.random(8))


def test_rectangles_use_rows_columns_and_list_order_with_zero_terrain_fill():
    recipe = terrain_recipe({
        "rects": [{"terrain": "water", "x": 2, "y": 0, "w": 3, "h": 2},
                  {"terrain": 5, "x": 3, "y": 1, "w": 1, "h": 2}],
        "fill": 0,
    })
    recipe["layers"] = {"terrain": {"dtype": "int16", "default": 5}}
    world = world_from_config(recipe)
    np.testing.assert_array_equal(world.layers["terrain"].data, [
        [0, 0, 2, 2, 2, 0, 0],
        [0, 0, 2, 5, 2, 0, 0],
        [0, 0, 0, 5, 0, 0, 0],
    ])
    np.testing.assert_array_equal(world.rng.random(8), np.random.default_rng(31).random(8))


def test_rectangle_edits_notify_paths_after_painting(monkeypatch):
    notifications = []

    def changed(world):
        if world.terrains.layer is not None:
            notifications.append(world.terrains.layer.data.copy())

    monkeypatch.setattr(World, "_paths_changed", changed)
    world = world_from_config(terrain_recipe({
        "fill": "land",
        "rects": [{"terrain": "water", "x": 1, "y": 0, "w": 2, "h": 1}],
    }))
    assert len(notifications) == 2
    assert (notifications[0] == 0).all()
    np.testing.assert_array_equal(notifications[1], world.layers["terrain"].data)
    assert notifications[1][0, 1] == 2


@pytest.mark.parametrize("rectangle", [
    {"x": 7, "y": 0, "w": 0, "h": 3},
    {"x": 0, "y": 3, "w": 7, "h": 0},
    {"x": 7, "y": 3, "w": 0, "h": 0},
])
def test_zero_extent_rectangles_are_noops_without_grid_allocation(rectangle, monkeypatch):
    notifications = []
    monkeypatch.setattr(World, "_paths_changed", lambda world: notifications.append(True))
    world = world_from_config(terrain_recipe({"rects": [{"terrain": "water", **rectangle}]}))
    assert world.layers == {} and len(notifications) == 3  # Definitions only.
    np.testing.assert_array_equal(world.rng.random(8), np.random.default_rng(31).random(8))


@pytest.mark.parametrize("update", [
    {"x": 1.0}, {"y": "1"}, {"w": 1.5}, {"h": None},
    {"x": True}, {"y": False}, {"w": True}, {"h": False},
    {"x": -1}, {"y": -1}, {"w": -1}, {"h": -1},
    {"x": 7, "w": 1}, {"y": 3, "h": 1},
    {"x": 6, "w": 2}, {"y": 2, "h": 2},
    {"x": 8, "w": 0}, {"y": 4, "h": 0}, {"w": 10 ** 40},
])
def test_invalid_rectangles_fail_before_numpy_can_clip_or_wrap(update):
    rectangle = {"terrain": "water", "x": 1, "y": 1, "w": 2, "h": 1, **update}
    recipe = terrain_recipe({"rects": [rectangle]})
    before = deepcopy(recipe)
    with pytest.raises(ConfigError, match=r"terrain_init.rects\[0\]") as caught:
        world_from_config(recipe)
    assert isinstance(caught.value.__cause__, (TypeError, ValueError))
    assert recipe == before


@pytest.mark.parametrize("initialization,location", [
    ({"rectangle": []}, "terrain_init"),
    ({"noise": None}, "terrain_init.noise"),
    ({"noise": {}}, "terrain_init.noise"),
    ({"noise": {"bands": [], "octave": 3}}, "terrain_init.noise"),
    ({"noise": {"bands": {}}}, "terrain_init.noise"),
    ({"noise": {"bands": [["land"]]}}, r"terrain_init.noise.bands\[0\]"),
    ({"blobs": {}}, "terrain_init.blobs"),
    ({"blobs": ["water"]}, r"terrain_init.blobs\[0\]"),
    ({"blobs": [{"terrain": "water"}]}, r"terrain_init.blobs\[0\]"),
    ({"blobs": [{"terrain": "water", "count": 1, "radii": [1, 2]}]}, r"terrain_init.blobs\[0\]"),
    ({"blobs": [{"terrain": "water", "count": 1, "radius": "12"}]}, r"terrain_init.blobs\[0\]"),
    ({"blobs": [{"terrain": "water", "count": 1, "radius": [1]}]}, r"terrain_init.blobs\[0\]"),
    ({"rects": {}}, "terrain_init.rects"),
    ({"rects": ["water"]}, r"terrain_init.rects\[0\]"),
    ({"rects": [{"terrain": "water", "x": 0, "y": 0, "w": 1}]}, r"terrain_init.rects\[0\]"),
    ({"rects": [{"terrain": "water", "x": 0, "y": 0, "w": 1, "h": 1, "widht": 2}]},
     r"terrain_init.rects\[0\]"),
])
def test_malformed_terrain_sections_include_precise_context(initialization, location):
    with pytest.raises(ConfigError, match=location) as caught:
        world_from_config(terrain_recipe(initialization))
    assert isinstance(caught.value.__cause__, (TypeError, ValueError))


@pytest.mark.parametrize("initialization,location", [
    ({"noise": {"bands": []}}, "terrain_init.noise"),
    ({"noise": {"bands": [["land", 1]], "scale": 0}}, "terrain_init.noise"),
    ({"noise": {"bands": [["land", 1]], "octaves": 0}}, "terrain_init.noise"),
    ({"noise": {"bands": [["land", 1]], "octaves": True}}, "terrain_init.noise"),
    ({"noise": {"bands": [["land", float("nan")]]}}, "terrain_init.noise"),
    ({"blobs": [{"terrain": "water", "count": -1}]}, r"terrain_init.blobs\[0\]"),
    ({"blobs": [{"terrain": "water", "count": .5}]}, r"terrain_init.blobs\[0\]"),
    ({"blobs": [{"terrain": "water", "count": True}]}, r"terrain_init.blobs\[0\]"),
    ({"blobs": [{"terrain": "water", "count": 1, "radius": [2, 1]}]}, r"terrain_init.blobs\[0\]"),
])
def test_existing_worldgen_parameter_errors_are_chained(initialization, location):
    with pytest.raises(ConfigError, match=location) as caught:
        world_from_config(terrain_recipe(initialization))
    assert isinstance(caught.value.__cause__, (TypeError, ValueError))


@pytest.mark.parametrize("initialization,location", [
    ({"fill": "missing"}, "terrain_init.fill"),
    ({"noise": {"bands": [["missing", 1]]}}, "terrain_init.noise"),
    ({"blobs": [{"terrain": "missing", "count": 0}]}, r"terrain_init.blobs\[0\]"),
    ({"rects": [{"terrain": "missing", "x": 0, "y": 0, "w": 0, "h": 0}]},
     r"terrain_init.rects\[0\]"),
])
def test_unknown_terrain_references_fail_even_for_noops(initialization, location):
    with pytest.raises(ConfigError, match=location) as caught:
        world_from_config(terrain_recipe(initialization))
    assert isinstance(caught.value.__cause__, UnknownTerrainError)
