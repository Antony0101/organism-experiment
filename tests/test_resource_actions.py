"""Resource action effects and events are checked through scheduled execution."""

import pytest

from simworld import Consume, Emit, Position, World


def test_consume_reports_actual_take_and_second_request_sees_empty_field():
    world = World(3, 2, shuffle_actions=False)
    food = world.define_field("food", max=10)
    food.set(1, 0, 2)
    entity = world.spawn(Position(1.5, 0.5))
    events = []
    world.on("consumed")(lambda w, event: events.append(event))
    world.act(entity, [Consume("food", 10), Consume("food", 10)])
    world.step()
    assert food.get(1, 0) == 0
    assert len(events) == 1 and events[0].amount == 2
    assert events[0].entity == entity and events[0].field == "food"
    assert world.actions.applied["consume"] == 1
    assert world.actions.rejected[("consume", "field empty here")] == 1


@pytest.mark.parametrize("position,amount", [(Position(-0.1, 0), 1),
                                            (Position(3, 0), 1), (Position(), 0), (Position(), -1)])
def test_invalid_consumption_rejects_without_changing_resources(position, amount):
    world = World(3, 2)
    field = world.define_field("food", initial=2, max=10)
    entity = world.spawn(position)
    world.act(entity, Consume("food", amount))
    world.step()
    assert field.total() == 12
    assert world.actions.rejected[("consume", "nothing to consume")] == 1


def test_emit_clamps_and_reports_actual_added_amount_including_zero():
    world = World(3, 2, shuffle_actions=False)
    field = world.define_field("signal", max=3)
    entity = world.spawn(Position())
    seen = []
    world.on("emitted")(lambda w, event: seen.append(event.amount))
    world.act(entity, [Emit("signal", 10), Emit("signal", 10)])
    world.step()
    assert field.get(0, 0) == 3 and seen == [3, 0]
    assert world.actions.applied["emit"] == 2
    world.get(entity, Position).x = -0.1
    world.act(entity, Emit("signal", 1))
    world.step()
    assert world.actions.rejected[("emit", "outside the world")] == 1


def test_real_resource_contention_is_seeded_and_does_not_add_energy(clean_components):
    from simworld import component

    @component(name="ResourceEnergy")
    class Energy:
        value: float = 5

    world = World(3, 2, seed=3, energy_component="ResourceEnergy")
    first = world.spawn(Position(), Energy())
    second = world.spawn(Position(), Energy())
    world.define_field("food", initial=1, max=1)
    seen = []
    world.on("consumed")(lambda w, event: seen.append(event.entity))
    world.act(first, Consume("food"))
    world.act(second, Consume("food"))
    world.step()
    assert seen == [second]
    assert world.get(first, Energy).value == world.get(second, Energy).value == 5
