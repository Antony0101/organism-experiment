"""Invalid positions must fail before allocating or attaching any world data."""

import pytest

from simworld import Appearance, Position, World


def _state(world):
    """Include reference identity, insertion order, allocator and spatial buckets."""
    return (
        world._alloc.to_dict(),
        [(name, id(store), [(entity, id(comp)) for entity, comp in store.items()])
         for name, store in world._stores.items()],
        list(world._names.items()),
        list(world._entity_names.items()),
        dict(world.spatial._where),
        {cell: set(entities) for cell, entities in world.spatial._cells.items()},
    )


@pytest.mark.parametrize("coordinate", [float("nan"), float("inf"), -float("inf"), None])
@pytest.mark.parametrize("axis", ["x", "y"])
@pytest.mark.parametrize("position_first", [False, True])
def test_invalid_spawn_position_preserves_allocator_stores_names_and_spatial(
    coordinate, axis, position_first,
):
    world = World(cell_size=2)
    survivor = world.spawn(Position(1, 1), name="survivor")
    recycled = world.spawn()
    world.despawn(recycled)
    position = Position(10, 10)
    setattr(position, axis, coordinate)
    components = [position, Appearance()] if position_first else [Appearance(), position]
    before = _state(world)

    with pytest.raises((TypeError, ValueError, OverflowError)):
        world.spawn(*components, name="invalid")

    assert _state(world) == before
    assert world.nearby((1, 1), 0) == [survivor]
    assert world.spawn() == recycled + (1 << 32)


@pytest.mark.parametrize("coordinate", [float("nan"), float("inf"), -float("inf"), None])
@pytest.mark.parametrize("axis", ["x", "y"])
@pytest.mark.parametrize("already_positioned", [False, True])
def test_invalid_add_position_preserves_all_component_instances_and_spatial_results(
    coordinate, axis, already_positioned,
):
    world = World(cell_size=2)
    appearance = Appearance((1, 2, 3))
    original = Position(1, 1)
    entity = world.spawn(appearance, *([original] if already_positioned else []))
    neighbor = world.spawn(Position(1, 1))
    position = Position(10, 10)
    setattr(position, axis, coordinate)
    before = _state(world)

    with pytest.raises((TypeError, ValueError, OverflowError)):
        world.add(entity, Appearance((4, 5, 6)), position)

    assert _state(world) == before
    assert world.get(entity, Appearance) is appearance
    if already_positioned:
        assert world.get(entity, Position) is original
    assert world.nearby((1, 1), 0) == ([entity, neighbor] if already_positioned else [neighbor])
    assert world.nearby((10, 10), 0) == []


def test_add_preflights_every_position_before_applying_repeated_component_replacements():
    world = World(cell_size=2)
    original = Position(1, 1)
    entity = world.spawn(original)
    before = _state(world)

    with pytest.raises(ValueError):
        world.add(entity, Position(10, 10), Position(float("nan"), 0))

    assert _state(world) == before
    assert world.get(entity, Position) is original
    assert world.nearby((1, 1), 0) == [entity]
    assert world.nearby((10, 10), 0) == []

    final = Position(20, 20)
    world.add(entity, Position(10, 10), final)
    assert world.get(entity, Position) is final
    assert world.nearby((1, 1), 0) == []
    assert world.nearby((20, 20), 0) == [entity]


@pytest.mark.parametrize("operation", ["spawn", "add"])
def test_queued_invalid_position_changes_no_world_state_beyond_reserved_spawn_id(operation):
    world = World(cell_size=2)
    original = Position(1, 1)
    entity = world.spawn(original, name="existing")
    position = Position(10, 10)
    if operation == "spawn":
        reserved = world.commands.spawn(Appearance(), position, name="queued")
    else:
        world.commands.add(entity, Appearance(), position)
    # Queued commands retain references and validate at apply time.
    position.y = None
    before = _state(world)

    with pytest.raises(TypeError):
        world.commands.apply()

    assert _state(world) == before
    assert world.get(entity, Position) is original
    assert world.nearby((1, 1), 0) == [entity]
    if operation == "spawn":
        assert world.is_alive(reserved)
        assert world.components_of(reserved) == {}
        assert world.name_of(reserved) is None


def test_invalid_prefab_position_overrides_do_not_allocate_or_attach_other_components():
    world = World()
    world.define_prefab("marker", {"Appearance": {}, "Position": {"x": 1, "y": 2}})
    before = _state(world)

    with pytest.raises(ValueError):
        world.spawn_prefab("marker", entity_name="invalid", Position={"x": float("nan")})

    assert _state(world) == before
    entity = world.spawn_prefab("marker", entity_name="valid")
    assert world.get(entity, Position) == Position(1, 2)
    assert world.nearby((1, 2), 0) == [entity]
