"""The package root exposes the stable engine API promised by the blueprint."""

import importlib
import inspect
from pathlib import Path
import subprocess
import sys

import pytest

import simworld as sw
from simworld import errors


REQUIRED = {
    "World", "WorldSettings", "world_from_config", "component", "prop", "system",
    "on", "action", "brain", "brain_function", "module", "Module", "Layer",
    "Terrain", "Position", "Appearance", "Energy", "Metabolism", "Mover", "Age",
    "Genome", "Reproduction", "Brain", "RandomWalk", "SeekField", "RuleBrain",
    "CallableBrain", "Policy", "make_policy", "Action", "Move", "MoveTo", "GoTo",
    "GoToBrain", "PathFinder", "find_path", "get_pathfinder", "Consume", "Emit",
    "Attack", "Reproduce", "Event", "SpatialHash", "COMPONENTS", "BRAINS",
    "BUILTIN_MODULES", "DEFAULT_STAGES", "render_rgb", "render_ascii", "save_png",
    "save_frame", "encode_png", "worldgen", "define_terrain", "define_layer",
    "define_field", "define_prefab", "entity_index", "entity_generation", "__version__",
}
LEGACY_EXTRAS = {"Custom", "BRAIN_FUNCTIONS"}
ERROR_TYPES = {
    name: cls for name, cls in inspect.getmembers(errors, inspect.isclass)
    if cls.__module__ == errors.__name__ and issubclass(cls, Exception)
}


def test_public_exports_match_the_required_names_errors_and_existing_extras():
    expected = REQUIRED | LEGACY_EXTRAS | ERROR_TYPES.keys()
    assert set(sw.__all__) == expected
    assert len(sw.__all__) == len(expected)
    assert all(hasattr(sw, name) for name in expected)
    assert sw.__version__ == "0.1.0"


@pytest.mark.parametrize("name,module", [
    ("world_from_config", "simworld.config"),
    ("Layer", "simworld.layers"), ("Terrain", "simworld.terrain"),
    ("SpatialHash", "simworld.spatial"),
    ("render_rgb", "simworld.render"), ("render_ascii", "simworld.render"),
    ("save_png", "simworld.render"), ("save_frame", "simworld.render"),
    ("encode_png", "simworld.render"),
])
def test_public_helpers_are_direct_aliases_of_their_implementations(name, module):
    assert getattr(sw, name) is getattr(importlib.import_module(module), name)


def test_worldgen_is_the_real_module_and_every_error_is_the_same_class():
    assert sw.worldgen is importlib.import_module("simworld.worldgen")
    for name, cls in ERROR_TYPES.items():
        assert getattr(sw, name) is cls


def test_wildcard_import_exports_version_and_excludes_parent():
    namespace = {}
    exec("from simworld import *", namespace)
    assert namespace.keys() - {"__builtins__"} == REQUIRED | LEGACY_EXTRAS | ERROR_TYPES.keys()
    assert namespace["__version__"] == "0.1.0"
    from simworld.components import Parent

    assert "Parent" not in sw.__all__ and not hasattr(sw, "Parent")
    assert sw.COMPONENTS.get("Parent").cls is Parent


def test_fresh_root_import_registers_all_builtin_modules_and_components():
    script = '''
import simworld as sw
expected_components = {
    "Position", "Appearance", "Parent", "Brain", "Mover", "Energy",
    "Metabolism", "Age", "Genome", "Reproduction",
}
assert expected_components <= set(sw.COMPONENTS.names())
world = sw.World(modules=sw.BUILTIN_MODULES)
assert list(world.modules) == ["core", *sw.BUILTIN_MODULES]
assert all(world.modules[name].builtin for name in sw.BUILTIN_MODULES)
assert "Parent" not in sw.__all__
assert sw.__version__ == "0.1.0"
'''
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""


def test_package_root_alone_builds_a_recipe_renders_and_saves_png(tmp_path):
    world = sw.world_from_config({
        "width": 3, "height": 2, "seed": 7, "modules": [],
        "terrains": [{"name": "land", "id": 0, "color": [12, 34, 56], "char": "."}],
        "terrain_init": {"fill": "land"},
        "fields": {"signal": {"initial": 0.5, "max": 1}},
        "prefabs": {"dot": {"Position": {}, "Appearance": {"color": [200, 100, 50]}}},
        "spawn": [{"prefab": "dot", "overrides": {"Position": {"x": 1.5, "y": 0.5}}}],
    })
    assert isinstance(world, sw.World)
    assert isinstance(world.layers["signal"], sw.Layer)
    assert isinstance(world.terrain_at(0, 0), sw.Terrain)
    assert isinstance(world.spatial, sw.SpatialHash)
    assert sw.render_ascii(world) == ".o.\n..."
    rgb = sw.render_rgb(world, fields=[], scale=2)
    assert rgb.shape == (4, 6, 3)
    assert rgb[0, 0].tolist() == [12, 34, 56]
    assert rgb[0, 2].tolist() == [200, 100, 50]
    png = sw.encode_png(rgb)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    path = sw.save_png(tmp_path / "pixels.png", rgb)
    frame = sw.save_frame(world, tmp_path / "frame.png", fields=[], scale=2)
    assert path.read_bytes() == frame.read_bytes() == png
    positions = sw.worldgen.random_positions(world, 1)
    assert len(positions) == 1 and 0 <= positions[0][0] < 3 and 0 <= positions[0][1] < 2
