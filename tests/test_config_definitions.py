"""Recipes apply definitions in dependency order, independently of key order."""
from copy import deepcopy
import textwrap

import pytest

from simworld import BUILTIN_MODULES, COMPONENTS, ConfigError
from simworld.config import world_from_config


def test_default_modules_and_explicit_empty_modules_differ():
    default = world_from_config({})
    empty = world_from_config({"modules": []})
    assert list(default.modules) == ["core", *BUILTIN_MODULES]
    assert "terrain" in default.layers and "update_fields" in default.scheduler.systems
    assert list(empty.modules) == ["core"] and empty.layers == {}


def test_definitions_follow_dependencies_and_do_not_mutate_recipe(tmp_path, clean_components):
    (tmp_path / "recipe.py").write_text(textwrap.dedent('''
        from simworld import component, define_layer, define_terrain
        @component
        class RecipePayload:
            value: int = 3
        define_terrain("plugin_land", 1, fertility=2)
        define_layer("plugin_data", default=5)
        def setup(world):
            assert world.terrains.get("module_land").id == 0
            assert world.settings.extra["tags"] == ["recipe"]
    '''), encoding="utf-8")
    recipe = {
        "prefabs": {"actor": {"RecipePayload": {"value": 7}, "Position": {}}},
        "fields": {"food": {"initial": 1, "max": 5, "regrow": .1, "regrow_by": "fertility"}},
        "layers": {"paint": {"dtype": "int16", "default": 2, "fill": 8, "author": "recipe"}},
        "terrains": [{"name": "recipe_land", "id": 2, "fertility": 4}],
        "plugins": [tmp_path],
        "modules": [{"name": "terrain", "options": {"terrains": [{"name": "module_land", "id": 0, "fertility": 1}]}}],
        "width": 4, "height": 2, "seed": 5,
        "settings": {"shuffle_actions": False}, "extra": {"tags": ["recipe"]},
    }
    before = deepcopy(recipe)
    world = world_from_config(recipe)
    assert list(world.terrains.by_name) == ["module_land", "plugin_land", "recipe_land"]
    assert list(world.layers) == ["terrain", "plugin_data", "paint", "food"]
    assert world.module_options("terrain") == recipe["modules"][0]["options"]
    assert world.plugin_names() == ["plugin:recipe"]
    paint = world.layers["paint"]
    assert (paint.data == 8).all() and paint.default == 2 and paint.dtype.name == "int16"
    assert paint.props == {"author": "recipe"}
    assert world.layers["food"].props["regrow_by"] == "fertility"
    entity = world.spawn_prefab("actor")
    assert world.get(entity, "RecipePayload").value == 7
    assert type(world.get(entity, "RecipePayload")) is COMPONENTS.get("RecipePayload").cls
    world.settings.extra["tags"].append("changed")
    world.module_options("terrain")["terrains"][0]["fertility"] = 9
    assert recipe == before


def test_layer_fill_distinguishes_zero_from_omission():
    world = world_from_config({"modules": [], "layers": {
        "zero": {"default": 9, "fill": 0}, "default": {"default": 9},
        "vector": {"shape": [2], "fill": [2, 3]},
    }})
    assert (world.layers["zero"].data == 0).all()
    assert (world.layers["default"].data == 9).all()
    assert world.layers["vector"].data[0, 0].tolist() == [2, 3]


@pytest.mark.parametrize("section,value,location", [
    ("modules", ["missing_recipe_module"], r"modules\[0\]"),
    ("plugins", ["/missing/simworld_recipe_plugins"], r"plugins\[0\]"),
    ("terrains", [{"name": "invalid", "id": -1}], r"terrains\[0\]"),
    ("layers", {"bad": {"dtype": "not-a-dtype"}}, "layers.*bad"),
    ("fields", {"bad": {"regrow": .1}}, "fields.*bad"),
    ("prefabs", {"bad": {"RecipeMissingComponent": {}}}, "prefabs.*bad"),
])
def test_definition_failures_report_section_and_original_cause(section, value, location):
    recipe = {"modules": [], section: value}
    before = deepcopy(recipe)
    with pytest.raises(ConfigError, match=location) as caught:
        world_from_config(recipe)
    assert caught.value.__cause__ is not None
    assert recipe == before
