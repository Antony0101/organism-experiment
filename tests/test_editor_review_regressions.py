import dataclasses as dc

import pytest

from simworld import World, component
from simworld.editor import (Brush, CommandStack, ComponentSchema, FieldSchema, PaintLayer,
                             SchemaError, SchemaStore, SetField, ValidationError, WorldSnapshot,
                             world_fingerprint)


def test_snapshot_preserves_rng_references_used_by_surviving_systems():
    world = World(seed=7)
    held = world.rng
    @world.system()
    def sample(world):
        world.resources["sample"] = float(held.random())
    snap = WorldSnapshot.capture(world)
    before = world_fingerprint(world)
    world.step()
    first = world.resources["sample"]
    for _ in range(2):
        snap.restore(world)
        assert world.rng is held and world_fingerprint(world) == before
        world.step()
        assert world.resources["sample"] == first


def test_snapshot_preserves_shared_structured_resource_graph_on_every_restore():
    world = World()
    shared = {"items": []}
    world.resources.update(a=shared, b=shared, nested={"shared": shared})
    snap = WorldSnapshot.capture(world)
    for _ in range(2):
        snap.restore(world)
        assert world.resources["a"] is world.resources["b"] is world.resources["nested"]["shared"]
        world.resources["a"]["items"].append(1)
        assert world.resources["b"]["items"] == [1]


def test_snapshot_resource_aliases_to_reserved_runtime_objects_remain_canonical():
    world = World()
    world.resources.update(held_rng=world.rng, held_settings=world.settings)
    snap = WorldSnapshot.capture(world)
    world.settings.extra["play"] = True
    snap.restore(world)
    assert world.resources["held_rng"] is world.rng
    assert world.resources["held_settings"] is world.settings
    assert world.settings.extra == {}


def test_property_setters_are_rejected_without_mutating_shared_data(clean_components):
    @component
    @dc.dataclass
    class Checked:
        value: int = 0
        notes: list = dc.field(default_factory=list)
        def __init__(self):
            self._value, self.notes = 0, []
        @property
        def value(self):
            return self._value
        @value.setter
        def value(self, value):
            self.notes.append(value)
            raise ValueError("rejected")
    world, stack = World(), CommandStack()
    entity = world.spawn(Checked())
    before = world_fingerprint(world)
    with pytest.raises(ValidationError):
        stack.execute(world, SetField(entity, Checked, "value", 2))
    assert world_fingerprint(world) == before and not stack.can_undo


def test_named_terrain_layer_paint_invalidates_paths_even_with_default_kind():
    world, stack = World(3, 1), CommandStack()
    world.define_terrain("land", 0)
    world.define_terrain("rock", 1, passable=False)
    world.define_layer("terrain", dtype="int16")
    assert world.find_path((0, 0), (2, 0))
    stack.execute(world, PaintLayer("terrain", 1.5, .5, Brush(radius=0, value="rock")))
    assert world.find_path((0, 0), (2, 0)) is None
    stack.undo(world)
    assert world.find_path((0, 0), (2, 0))


@pytest.mark.parametrize("name", ["K", "ｘ"])
def test_schema_rejects_non_normalized_identifiers_before_class_generation(name):
    with pytest.raises(SchemaError, match="normal"):
        FieldSchema(name)
