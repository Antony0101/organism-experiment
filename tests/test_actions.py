"""Action requests and the incremental validation/execution pipeline."""

import dataclasses as dc

import pytest

from simworld import World
from simworld.actions import (
    Action, ActionDef, ActionSystem, Attack, Consume, Custom, Emit,
    GoTo, Move, MoveTo, Reproduce,
)
from simworld.errors import UnknownActionError


@pytest.mark.parametrize("form", ["single", "list", "tuple", "generator", "none"])
def test_submit_accepts_actions_iterables_and_none_without_executing(form):
    world = World()
    called = []
    world.actions.register(ActionDef("probe", lambda w, e, a: called.append(a)))
    a, b = Custom("probe", value=1), Custom("probe", value=2)
    value = {"single": a, "list": [a, b], "tuple": (a, b),
             "generator": (x for x in [a, b]), "none": None}[form]
    assert world.act(123, value) is None  # Liveness is checked during execution.
    expected = [] if form == "none" else [(123, a)] if form == "single" else [(123, a), (123, b)]
    assert world.actions.queue == expected and called == []


def test_submit_rejects_unknown_and_missing_handlers_immediately():
    from simworld.errors import ActionError
    world = World()
    with pytest.raises(UnknownActionError):
        world.act(1, Custom("unknown"))
    with pytest.raises(ActionError, match="reproduction.*world.use"):
        world.act(1, Reproduce())
    assert world.actions.queue == []
    with pytest.raises(TypeError, match="Action"):
        world.act(1, "move")


def test_iterable_submission_preserves_prior_valid_items_on_a_later_error():
    world = World()
    world.actions.register(ActionDef("probe", lambda w, e, a: None))
    a = Custom("probe")
    with pytest.raises(UnknownActionError):
        world.act(1, [a, Custom("unknown")])
    assert world.actions.queue == [(1, a)]


@pytest.mark.parametrize("act,kind,fields", [
    (Move(), "move", {"dx": 0.0, "dy": 0.0}),
    (MoveTo(2, 3), "move_to", {"x": 2, "y": 3}),
    (GoTo(4, 5), "go_to", {"x": 4, "y": 5}),
    (Consume(), "consume", {"field": "", "amount": 1.0}),
    (Emit(), "emit", {"field": "", "amount": 1.0}),
    (Attack(), "attack", {"target": 0, "damage": 1.0, "range": 1.5, "steal": 0.0}),
    (Reproduce(), "reproduce", {}),
])
def test_request_kinds_and_data_defaults(act, kind, fields):
    assert isinstance(act, Action) and act.kind == kind
    assert dc.asdict(act) == fields


def test_custom_payload_and_missing_attribute_diagnostics():
    request = Custom("heal", amount=3)
    assert isinstance(request, Action) and request.kind == "heal"
    assert request.amount == request.data["amount"] == 3
    with pytest.raises(AttributeError, match="heal.*missing.*amount"):
        request.missing


def test_world_action_definitions_and_lookup_are_independent():
    first, second = World(), World()
    assert isinstance(first.actions, ActionSystem)
    for spelling in ["MoveTo", "MOVE_TO", "moveto", "move_to"]:
        assert first.actions.find(spelling).cls is MoveTo
    assert first.actions.find("GoTo").cls is GoTo
    assert first.actions.get("reproduce").handler is None
    original = second.actions.get("move").handler
    first.actions.set_handler("move", lambda w, e, a: None, cost=2)
    assert second.actions.get("move").handler is original
    assert first.actions.get("move").cost == 2
    with pytest.raises(UnknownActionError, match="move"):
        first.actions.find("movv")


def test_registration_copies_origin_and_set_handler_preserves_unspecified_options():
    world = World()
    definition = ActionDef("heal", cls=Custom, cost=3, validate=lambda w, e, a: True)
    world._current_module = "example"
    world.actions.register(definition)
    stored = world.actions.get("heal")
    assert stored is not definition and stored.module == "example"
    assert definition.module is None
    handler = lambda w, e, a: None
    world.actions.set_handler("heal", handler)
    assert stored.handler is handler and stored.cost == 3 and stored.validate is definition.validate
    world.actions.set_handler("heal", handler, cost=0)
    assert stored.cost == 0


@pytest.fixture
def energy_world(clean_components):
    from simworld import component

    @component(name="TestActionEnergy")
    class Energy:
        value: float = 5
        max: float = 10

    world = World(energy_component="TestActionEnergy", shuffle_actions=False)
    return world, world.spawn(Energy()), Energy


@pytest.mark.parametrize("validation,reason", [(None, None), (True, None),
                                               (False, "validation failed"), ("denied", "denied")])
def test_processing_validates_then_calls_and_charges_only_success(energy_world, validation, reason):
    world, entity, Energy = energy_world
    seen = []
    world.actions.register(ActionDef("probe", lambda w, e, a: seen.append(a),
                                     cost=5, validate=lambda w, e, a: validation))
    request = Custom("probe")
    world.act(entity, request)
    world.actions.process()
    assert seen == ([request] if reason is None else [])
    assert world.get(entity, Energy).value == (0 if reason is None else 5)
    assert world.actions.applied["probe"] == (1 if reason is None else 0)
    if reason is not None:
        assert world.actions.rejected[("probe", reason)] == 1
    assert world.actions.queue == []


@pytest.mark.parametrize("mode,reason", [("false", "handler returned False"),
                                       ("raise", "custom refusal"), ("empty", "rejected")])
def test_handler_rejections_pay_nothing(energy_world, mode, reason):
    from simworld import ActionRejected
    world, entity, Energy = energy_world

    def handle(w, e, a):
        if mode == "false":
            return False
        raise ActionRejected("custom refusal" if mode == "raise" else "")

    world.actions.register(ActionDef("probe", handle, cost=2))
    world.act(entity, Custom("probe"))
    world.actions.process()
    assert world.get(entity, Energy).value == 5
    assert world.actions.rejected[("probe", reason)] == 1


def test_affordability_callable_cost_and_missing_energy_waiver(energy_world):
    world, entity, Energy = energy_world
    other = world.spawn()
    seen = []
    world.actions.register(ActionDef("probe", lambda w, e, a: seen.append(e), cost=lambda w, e, a: 6))
    world.act(entity, Custom("probe"))
    world.act(other, Custom("probe"))
    world.actions.process()
    assert seen == [other] and world.get(entity, Energy).value == 5
    assert world.actions.rejected[("probe", "insufficient energy")] == 1


def test_liveness_module_gate_and_optional_rejection_events():
    world = World(shuffle_actions=False)
    entity = world.spawn()
    world.actions.register(ActionDef("probe", lambda w, e, a: None, module="off"))
    world.module_enabled = lambda name: False
    world.act(entity, Custom("probe"))
    world.actions.process()
    assert world.actions.rejected[("probe", "module 'off' disabled")] == 1
    assert not world.events.queue
    events = []
    world.on("action_rejected")(lambda w, event: events.append(event))
    world.act(0, Custom("probe"))
    world.actions.process()
    world.events.dispatch()
    assert events[0].entity == 0 and events[0].reason == "entity not alive"


def test_unexpected_handler_errors_propagate_and_new_submissions_remain_queued(energy_world):
    world, entity, Energy = energy_world

    def fail(w, e, a):
        w.act(e, Custom("later"))
        raise ValueError("unexpected")

    world.actions.register(ActionDef("probe", fail, cost=2))
    world.actions.register(ActionDef("later", lambda w, e, a: None))
    world.act(entity, Custom("probe"))
    with pytest.raises(ValueError, match="unexpected"):
        world.actions.process()
    assert world.get(entity, Energy).value == 5
    assert [act.kind for _, act in world.actions.queue] == ["later"]


def test_seeded_conflicts_are_sequential_and_follow_one_permutation():
    import numpy as np
    from simworld import ActionRejected
    world = World(seed=3)
    entities = [world.spawn(), world.spawn()]
    seen = []
    world.resources["food"] = 1

    def consume(w, e, a):
        seen.append(e)
        if not w.resources["food"]:
            raise ActionRejected("empty")
        w.resources["food"] -= 1
        w.resources["winner"] = e

    world.actions.register(ActionDef("claim", consume))
    for entity in entities:
        world.act(entity, Custom("claim"))
    world.step()
    assert seen == [entities[1], entities[0]]  # Seed 3's independently checked permutation.
    assert world.resources["winner"] == entities[1] and world.resources["food"] == 0
    assert world.actions.applied["claim"] == 1 and world.actions.rejected[("claim", "empty")] == 1
    expected = np.random.default_rng(3)
    expected.permutation(2)
    assert world.rng.bit_generator.state == expected.bit_generator.state


@pytest.mark.parametrize("count,shuffle", [(0, True), (1, True), (3, False)])
def test_empty_single_and_unshuffled_batches_do_not_draw_rng(count, shuffle):
    from copy import deepcopy
    world = World(seed=3, shuffle_actions=shuffle)
    entity = world.spawn()
    seen = []
    world.actions.register(ActionDef("probe", lambda w, e, a: seen.append(a.value)))
    before = deepcopy(world.rng.bit_generator.state)
    world.act(entity, [Custom("probe", value=i) for i in range(count)])
    world.step()
    assert seen == list(range(count))
    assert world.rng.bit_generator.state == before


def test_function_action_decorator_registers_explicitly_and_uses_validation_cost_pipeline(energy_world):
    from simworld import action
    world, entity, Energy = energy_world

    @action("heal", cost=1, validate=lambda w, e, a: a.amount > 0)
    def heal(w, e, a):
        w.add_energy(e, a.amount)

    assert "heal" not in world.actions.defs
    assert world.register(heal) is world
    assert world.actions.get("heal").handler is heal
    world.act(entity, [Custom("heal", amount=3), Custom("heal", amount=-1)])
    world.step()
    assert world.get(entity, Energy).value == 7
    assert world.actions.applied["heal"] == 1
    assert world.actions.rejected[("heal", "validation failed")] == 1


def test_action_class_methods_and_decorator_overrides_use_the_same_pipeline(energy_world):
    from simworld import action
    world, entity, Energy = energy_world

    @action("dash")
    class Dash(Action):
        def __init__(self, distance=2):
            self.distance = distance

        def validate(self, w, e):
            return self.distance > 0

        def cost(self, w, e):
            return 1

        def apply(self, w, e):
            w.resources["distance"] = self.distance

    world.register(Dash)
    assert world.actions.find("Dash").cls is Dash and Dash().kind == "dash"
    world.act(entity, [Dash(3), Dash(-1)])
    world.step()
    assert world.resources["distance"] == 3 and world.get_energy(entity) == 4
    assert world.actions.rejected[("dash", "validation failed")] == 1


def test_action_decorator_loading_context_captures_module_without_mutating_metadata():
    from simworld import action
    from simworld.registry import active_world, loading_into
    world = World()
    world._current_module = "example"
    with loading_into(world):
        @action("touch")
        def touch(w, e, a):
            w.resources["touched"] = e

    assert active_world() is None
    assert touch.__sim_action__.module is None
    assert world.actions.get("touch").module == "example"
    entity = world.spawn()
    world.act(entity, Custom("touch"))
    world.step()
    assert world.resources["touched"] == entity


def test_world_register_accepts_action_def_and_bad_action_classes_fail_early():
    from simworld import action
    world = World()
    definition = ActionDef("raw", lambda w, e, a: None)
    assert world.register(definition) is world
    assert world.actions.get("raw") is not definition
    with pytest.raises(TypeError, match="apply"):
        action("bad")(type("Bad", (Action,), {}))
