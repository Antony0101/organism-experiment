"""Configuration recipe loading, validation and staged application boundaries."""

from copy import deepcopy
import dataclasses as dc
import json

import numpy as np
import pytest

from simworld import BUILTIN_MODULES, World
from simworld.config import world_from_config
from simworld.errors import ConfigError


def test_world_from_config_dict_uses_world_defaults():
    world = world_from_config({})
    assert isinstance(world, World)
    assert dc.asdict(world.settings) == {
        "width": 64, "height": 64, "seed": 0, "dt": 1.0,
        "cell_size": 8.0, "energy_component": "Energy",
        "default_speed": 1.0, "shuffle_actions": True, "extra": {},
    }
    assert list(world.modules) == ["core", *BUILTIN_MODULES]
    assert list(world.layers) == ["terrain"] and world.terrains.names() == []
    assert world.count() == 0 and world.tick == 0 and world.time == 0
    np.testing.assert_array_equal(world.rng.random(5), np.random.default_rng(0).random(5))


def test_world_from_config_dict_applies_settings_and_owns_nested_extra():
    recipe = {
        "width": 7, "height": 3, "seed": 13, "dt": 0.25, "cell_size": 2,
        "settings": {"energy_component": "Fuel", "default_speed": 1.5,
                     "shuffle_actions": False},
        "extra": {"labels": ["café"], "nested": {"items": [1]}},
    }
    before = deepcopy(recipe)
    first, second = world_from_config(recipe), world_from_config(recipe)
    assert (first.width, first.height, first.dt) == (7, 3, 0.25)
    assert first.settings.cell_size == first.spatial.cell_size == 2
    assert first.settings.energy_component == "Fuel"
    assert first.settings.default_speed == 1.5
    assert first.settings.shuffle_actions is False
    assert first.resources["settings"] is first.settings
    first.settings.extra["labels"].append("first")
    first.settings.extra["nested"]["items"].append(2)
    assert recipe == before and second.settings.extra == before["extra"]
    np.testing.assert_array_equal(first.rng.random(5), np.random.default_rng(13).random(5))


@pytest.mark.parametrize("as_string", [False, True])
def test_world_from_config_json_file_and_determinism(tmp_path, as_string):
    recipe = {"width": 5, "height": 2, "seed": 91, "extra": {"label": "forêt"}}
    path = tmp_path / "recipe.json"
    path.write_text(json.dumps(recipe, ensure_ascii=False), encoding="utf-8")
    world = world_from_config(str(path) if as_string else path)
    expected = world_from_config(recipe)
    assert dc.asdict(world.settings) == dc.asdict(expected.settings)
    np.testing.assert_array_equal(world.rng.random(8), expected.rng.random(8))
    assert json.loads(path.read_text(encoding="utf-8")) == recipe


def test_all_empty_sections_and_null_extra_are_accepted():
    recipe = {
        "modules": [], "plugins": [], "terrains": [], "spawn": [],
        "layers": {}, "fields": {}, "prefabs": {}, "terrain_init": {},
        "settings": {}, "extra": None,
    }
    world = world_from_config(recipe)
    assert list(world.modules) == ["core"]
    assert world.settings.extra == {} and world.layers == {}
    assert recipe["extra"] is None


@pytest.mark.parametrize("value", [None, [], 1, True])
def test_config_input_requires_a_dictionary_or_path(value):
    with pytest.raises(ConfigError, match="dictionary|object") as caught:
        world_from_config(value)
    assert isinstance(caught.value.__cause__, TypeError)


@pytest.mark.parametrize("raw", ["[]", "null", "42", '"recipe"'])
def test_file_root_must_be_an_object_with_source_context(tmp_path, raw):
    path = tmp_path / "nonobject.json"
    path.write_text(raw, encoding="utf-8")
    with pytest.raises(ConfigError, match="nonobject.json") as caught:
        world_from_config(path)
    assert "object" in str(caught.value)
    assert isinstance(caught.value.__cause__, TypeError)


@pytest.mark.parametrize("failure", ["missing", "json", "utf8"])
def test_file_errors_keep_source_and_original_cause(tmp_path, failure):
    path = tmp_path / "broken.json"
    if failure == "json":
        path.write_text("{", encoding="utf-8")
    elif failure == "utf8":
        path.write_bytes(b"\xff")
    cause = {"missing": FileNotFoundError, "json": json.JSONDecodeError,
             "utf8": UnicodeDecodeError}[failure]
    with pytest.raises(ConfigError, match="broken.json") as caught:
        world_from_config(path)
    assert isinstance(caught.value.__cause__, cause)


@pytest.mark.parametrize("key", ["widht", "version", 7])
def test_unknown_config_keys_raise_useful_errors(key):
    with pytest.raises(ConfigError, match="Unknown|unknown") as caught:
        world_from_config({key: 1})
    assert repr(key) in str(caught.value) and "width" in str(caught.value)
    assert isinstance(caught.value.__cause__, ValueError)


@pytest.mark.parametrize("section,value", [
    ("settings", []), ("settings", None), ("extra", []),
    ("modules", {}), ("modules", "terrain"), ("plugins", "plugins"),
    ("plugins", None), ("terrains", {}), ("spawn", {}),
    ("layers", []), ("fields", []), ("prefabs", []), ("terrain_init", []),
])
def test_collection_types_are_checked_even_when_empty(section, value):
    with pytest.raises(ConfigError, match=section) as caught:
        world_from_config({section: value})
    assert isinstance(caught.value.__cause__, TypeError)


@pytest.mark.parametrize("settings", [
    {"default_speeed": 2}, {"width": 3}, {"extra": {}},
    {"modules": ["movement"]},
])
def test_settings_reject_unknown_or_top_level_names(settings):
    with pytest.raises(ConfigError, match="settings") as caught:
        world_from_config({"settings": settings})
    assert next(iter(settings)) in str(caught.value)
    assert isinstance(caught.value.__cause__, (TypeError, ValueError))


@pytest.mark.parametrize("recipe", [{"seed": -1}, {"cell_size": 0}])
def test_world_construction_errors_are_chained_with_settings_context(recipe):
    with pytest.raises(ConfigError, match="settings") as caught:
        world_from_config(recipe)
    assert isinstance(caught.value.__cause__, ValueError)


@pytest.mark.parametrize("entry", [
    3, [], {}, {"options": {}}, {"name": 3}, {"name": ""}, "",
    {"name": "terrain", "options": None}, {"name": "terrain", "options": []},
    {"name": "terrain", "option": {}},
])
def test_bad_module_entries_include_their_index(entry):
    with pytest.raises(ConfigError, match=r"modules\[0\]") as caught:
        world_from_config({"modules": [entry]})
    assert isinstance(caught.value.__cause__, (TypeError, ValueError))


@pytest.mark.parametrize("entry", [
    "land", [], {}, {"name": "land"}, {"id": 0}, {"name": 3, "id": 0},
])
def test_bad_terrain_entries_include_their_index(entry):
    with pytest.raises(ConfigError, match=r"terrains\[0\]") as caught:
        world_from_config({"terrains": [entry]})
    assert isinstance(caught.value.__cause__, (TypeError, ValueError))


@pytest.mark.parametrize("recipe,context", [
    ({"plugins": [3]}, r"plugins\[0\]"),
    ({"layers": {"heat": []}}, "layers.*heat"),
    ({"fields": {"food": None}}, "fields.*food"),
    ({"prefabs": {"walker": []}}, "prefabs.*walker"),
    ({"prefabs": {"walker": {"Position": []}}}, "Position"),
    ({"spawn": [3]}, r"spawn\[0\]"),
])
def test_nested_definition_collections_have_useful_context(recipe, context):
    with pytest.raises(ConfigError, match=context) as caught:
        world_from_config(recipe)
    assert isinstance(caught.value.__cause__, TypeError)


