"""Configured populations respect prefab overrides and one seeded sampling batch."""
from copy import deepcopy
import json
from pathlib import Path

import numpy as np
import pytest

from simworld import ConfigError, Position, worldgen
from simworld.config import world_from_config


def recipe():
    return {
        "width": 6, "height": 3, "seed": 11, "modules": [],
        "terrains": [{"name": "land", "id": 0}, {"name": "rock", "id": 1, "passable": False}],
        "terrain_init": {"fill": "land", "rects": [{"terrain": "rock", "x": 2, "y": 0, "w": 2, "h": 3}]},
        "prefabs": {"actor": {"Position": {"x": .25, "y": .75}, "Appearance": {}},
                    "token": {"Appearance": {}}},
    }


def test_generated_positions_match_one_bounded_passable_sampling_batch_without_mutating_inputs():
    config = recipe()
    expected = world_from_config(config)
    positions = worldgen.random_positions(expected, 12, area=[1, 0, 5, 2])
    config["spawn"] = [{"prefab": "actor", "count": 12, "area": [1, 0, 5, 2],
                        "overrides": {"Appearance": {"size": 3}}}]
    before = deepcopy(config)
    world = world_from_config(config)
    assert [(p.x, p.y) for _, p in world.query(Position)] == positions
    assert all(1 <= x < 5 and 0 <= y < 2 and world.terrains.passable_at(x, y) for x, y in positions)
    assert all(a.size == 3 for _, a in world.query("Appearance"))
    assert world.rng.bit_generator.state == expected.rng.bit_generator.state
    assert config == before and world.prefabs == before["prefabs"]
    first = next(world.query("Appearance"))[1]
    first.size = 9
    assert all(a.size == 3 for _, a in list(world.query("Appearance"))[1:])


@pytest.mark.parametrize("overrides,coordinates", [
    ({"Position": {"x": 1.25, "y": 2.25}}, (1.25, 2.25)),
    ({"Position.x": 1.25}, (1.25, .75)),
    ({"Position.y": 1.25}, (.25, 1.25)),
    ({"Position": {}}, (.25, .75)),
    ({"Position": Position(1.5, 2.5)}, (1.5, 2.5)),
    ({"Position": None}, None),
])
def test_position_pins_and_removal_suppress_all_sampling(overrides, coordinates):
    config = recipe()
    expected = world_from_config(config)
    config["spawn"] = [{"prefab": "actor", "count": 3, "area": [0, 0, .1, .1], "overrides": overrides}]
    world = world_from_config(config)
    assert world.count() == 3
    assert [(p.x, p.y) for _, p in world.query(Position)] == ([] if coordinates is None else [coordinates] * 3)
    assert world.rng.bit_generator.state == expected.rng.bit_generator.state


@pytest.mark.parametrize("prefab,overrides,position_count", [
    ("token", {}, 0), ("token", {"Position": {"x": 1, "y": 2}}, 2),
    ("token", {"Position.x": 1}, 2),
])
def test_nonposition_prefabs_and_added_positions_need_no_sampling(prefab, overrides, position_count):
    config = recipe()
    expected = world_from_config(config)
    config["spawn"] = [{"prefab": prefab, "count": 2, "overrides": overrides}]
    world = world_from_config(config)
    assert world.count() == 2 and world.count(Position) == position_count
    assert world.rng.bit_generator.state == expected.rng.bit_generator.state


@pytest.mark.parametrize("count,expected", [(None, 1), (0, 0), (4, 4)])
def test_default_and_explicit_counts(count, expected):
    config = recipe()
    baseline = world_from_config(config)
    entry = {"prefab": "actor"}
    if count is not None:
        entry["count"] = count
    config["spawn"] = [entry]
    world = world_from_config(config)
    assert world.count() == world.count(Position) == expected
    if count == 0:
        assert world.rng.bit_generator.state == baseline.rng.bit_generator.state


def test_passability_can_be_disabled_and_entries_keep_list_order():
    config = recipe()
    config["terrain_init"] = {"fill": "rock"}
    config["spawn"] = [{"prefab": "actor", "count": 3, "passable_only": False},
                       {"prefab": "token", "count": 2}]
    world = world_from_config(config)
    assert world.count() == 5 and world.count(Position) == 3
    assert list(world._stores["Position"]) == world.entities()[:3]
    assert all(not world.terrains.passable_at(p.x, p.y) for _, p in world.query(Position))


@pytest.mark.parametrize("entry", [
    {}, {"prefab": 5}, {"prefab": "missing"},
    {"prefab": "actor", "count": -1}, {"prefab": "actor", "count": True},
    {"prefab": "actor", "count": 1.5}, {"prefab": "actor", "count": "2"},
    {"prefab": "actor", "passable_only": "yes"}, {"prefab": "actor", "overrides": []},
    {"prefab": "actor", "counts": 2}, {"prefab": "actor", "area": [0, 1]},
    {"prefab": "actor", "area": [-1, 0, 2, 2]},
    {"prefab": "actor", "overrides": {"Position.z": 1}},
])
def test_population_errors_include_entry_context_and_preserve_input(entry):
    config = recipe()
    config["spawn"] = [entry]
    before = deepcopy(config)
    with pytest.raises(ConfigError, match=r"spawn\[0\]") as caught:
        world_from_config(config)
    assert caught.value.__cause__ is not None and config == before


def test_impossible_passable_population_has_chained_sampling_error():
    config = recipe()
    config["terrain_init"] = {"fill": "rock"}
    config["spawn"] = [{"prefab": "actor"}]
    with pytest.raises(ConfigError, match=r"spawn\[0\]") as caught:
        world_from_config(config)
    assert isinstance(caught.value.__cause__, RuntimeError)


def test_example_config_file_loads_reproducibly():
    path = Path(__file__).resolve().parents[1] / "examples/config_world.json"
    original = json.loads(path.read_text(encoding="utf-8"))
    first, second = world_from_config(path), world_from_config(str(path))
    assert first.count() == first.count("Position") == first.count("Brain") == 60
    assert first.prefabs == original["prefabs"]
    assert first.to_dict() == second.to_dict()
    first.run(3)
    second.run(3)
    assert first.to_dict() == second.to_dict()
    np.testing.assert_array_equal(first.rng.random(8), second.rng.random(8))
    assert json.loads(path.read_text(encoding="utf-8")) == original
