"""Event payloads, FIFO emission and world-local handler registration."""

from collections import deque

import pytest

import simworld
from simworld import World
from simworld.events import Event, EventBus, HandlerDef, on
from simworld.registry import active_world, loading_into
from simworld.systems import system


def test_event_exposes_payload_fields_and_keeps_a_readable_representation():
    payload = {"entity": 12, "amount": 2.5}
    event = Event("consumed", payload)
    assert event.name == "consumed" and event.data is payload
    assert event.entity == 12 and event.amount == 2.5
    assert "consumed" in repr(event) and "amount" in repr(event) and "2.5" in repr(event)
    payload["amount"] = 3
    assert event.amount == 3


def test_missing_event_attribute_identifies_the_event_and_available_fields():
    event = Event("consumed", {"entity": 12, "amount": 2.5})
    with pytest.raises(AttributeError) as error:
        event.amout
    message = str(error.value)
    assert all(word in message for word in ["consumed", "amout", "amount", "entity"])


def test_empty_event_attribute_error_is_helpful_to_hasattr_and_getattr_callers():
    event = Event("ready", {})
    assert not hasattr(event, "entity")
    assert getattr(event, "entity", None) is None
    with pytest.raises(AttributeError, match="ready.*entity.*none"):
        event.entity


def test_name_and_data_payload_keys_are_accessible_without_hiding_the_envelope():
    event = Event("notice", {"name": "payload name", "data": "payload data"})
    assert event.name == "notice"
    assert event.data["name"] == "payload name" and event.data["data"] == "payload data"


def test_handler_definition_defaults_match_the_registration_contract():
    def handle(world, event):
        pass

    definition = HandlerDef("born", handle)
    assert definition.event == "born" and definition.fn is handle
    assert definition.name == "" and definition.order == 0
    assert definition.module is None and definition.seq == 0
    assert simworld.Event is Event and simworld.on is on
    assert {"Event", "on"} <= set(simworld.__all__)


def test_each_world_owns_an_independent_empty_event_bus():
    first, second = World(), World()
    assert isinstance(first.events, EventBus) and isinstance(first.events.queue, deque)
    assert first.events is not second.events and first.events.queue is not second.events.queue
    assert first.events.handlers is not second.events.handlers
    assert not first.events.queue and first.events.handlers == {}
    assert first.events.dispatched == second.events.dispatched == 0
    first.events.emit("ready")
    assert not second.events.queue


def test_standalone_bus_uses_the_same_fifo_emission_api_as_world_owned_bus():
    bus = EventBus(World())
    assert bus.emit("first", value=1) is None
    bus.emit("second", value=2)
    first, second = bus.queue.popleft(), bus.queue.popleft()
    assert isinstance(first, Event) and isinstance(second, Event)
    assert (first.name, first.value, second.name, second.value) == ("first", 1, "second", 2)
    assert not bus.queue and bus.dispatched == 0


def test_emit_queues_unhandled_events_and_does_not_invoke_registered_handlers():
    world = World()
    calls = []
    world.events.add_handler(HandlerDef("ready", lambda w, e: calls.append(e)))
    world.events.add_handler(HandlerDef("*", lambda w, e: calls.append(e)))
    world.events.emit("unhandled", value=1)
    world.events.emit("ready", value=2)
    assert [event.name for event in world.events.queue] == ["unhandled", "ready"]
    assert calls == [] and world.events.dispatched == 0


def test_emissions_keep_separate_payload_dicts_and_shared_nested_values():
    bus = World().events
    nested = []
    bus.emit("first", nested=nested)
    bus.emit("second", nested=nested)
    first, second = bus.queue
    first.data["extra"] = 1
    assert "extra" not in second.data
    nested.append(3)
    assert first.nested is second.nested is nested


def test_has_handlers_checks_specific_names_and_wildcards_without_adding_topics():
    bus = World().events
    assert not bus.has_handlers("missing") and bus.handlers == {}
    bus.add_handler(HandlerDef("ready", lambda w, e: None))
    assert bus.has_handlers("ready") and not bus.has_handlers("other")
    bus.add_handler(HandlerDef("*", lambda w, e: None))
    assert bus.has_handlers("other") and bus.has_handlers("*")
    assert list(bus.handlers) == ["ready", "*"]


def test_handlers_sort_by_priority_then_global_registration_sequence():
    bus = World().events
    for event, name, order in [("food", "late", 5), ("food", "early", -2),
                               ("food", "tie", 5), ("other", "other", -100),
                               ("*", "wildcard", 0)]:
        bus.add_handler(HandlerDef(event, lambda w, e: None, name=name, order=order))
    assert [hd.name for hd in bus.handlers["food"]] == ["early", "late", "tie"]
    assert [hd.seq for hd in bus.handlers["food"]] == [1, 0, 2]
    assert bus.handlers["other"][0].seq == 3 and bus.handlers["*"][0].seq == 4


def test_reusing_a_handler_definition_keeps_registration_metadata_world_local():
    first, second = World(), World()
    definition = HandlerDef("ready", lambda w, e: None, name="shared", module="tag", seq=99)
    first.events.add_handler(HandlerDef("other", lambda w, e: None))
    first.events.add_handler(definition)
    second.events.add_handler(definition)
    a, b = first.events.handlers["ready"][0], second.events.handlers["ready"][0]
    assert a is not b and a is not definition and b is not definition
    assert (a.seq, b.seq, definition.seq) == (1, 0, 99)
    assert a.module == b.module == definition.module == "tag"
    a.order = 50
    assert b.order == definition.order == 0


def test_on_outside_a_loading_context_only_attaches_metadata_and_preserves_function():
    calls = []

    def handle(world, event):
        """Handle a ready event."""
        calls.append((world, event))

    assert on("ready", order=3, name="custom")(handle) is handle
    definition, = handle.__sim_handlers__
    assert isinstance(definition, HandlerDef)
    assert (definition.event, definition.name, definition.order) == ("ready", "custom", 3)
    assert definition.fn is handle and definition.module is None
    assert handle.__doc__ == "Handle a ready event." and calls == []
    assert World().events.handlers == {} and active_world() is None


def test_on_default_name_and_explicit_empty_name_follow_system_conventions():
    @on("ready")
    def ready(world, event):
        pass

    @on("ready", name="")
    def unnamed(world, event):
        pass

    assert ready.__sim_handlers__[0].name == "ready"
    assert unnamed.__sim_handlers__[0].name == ""


def test_stacked_on_decorators_keep_all_metadata_in_application_order():
    @on("born", order=2)
    @on("*", order=-1)
    def record(world, event):
        pass

    assert [(hd.event, hd.order) for hd in record.__sim_handlers__] == [("*", -1), ("born", 2)]
    assert all(hd.fn is record for hd in record.__sim_handlers__)


def test_active_context_registers_stacked_handlers_once_with_module_origin():
    world = World()
    world._current_module = "example"
    with loading_into(world):
        @on("born")
        @on("*")
        def record(world, event):
            pass

    assert list(world.events.handlers) == ["*", "born"]
    for index, hd in enumerate(record.__sim_handlers__):
        registered, = world.events.handlers[hd.event]
        assert registered.fn is record and registered.module == "example"
        assert registered.seq == index and registered is not hd
        assert hd.module is None and hd.seq == 0


def test_nested_loading_context_restores_the_handler_destination_after_errors():
    first, second = World(), World()
    with loading_into(first):
        @on("outer")
        def outer(world, event):
            pass

        with pytest.raises(RuntimeError, match="context probe"):
            with loading_into(second):
                @on("inner")
                def inner(world, event):
                    pass
                raise RuntimeError("context probe")

        assert active_world() is first

        @on("resumed")
        def resumed(world, event):
            pass

    assert active_world() is None
    assert list(first.events.handlers) == ["outer", "resumed"]
    assert list(second.events.handlers) == ["inner"]


def test_event_and_system_decorators_can_share_a_function_without_losing_metadata():
    world = World()
    with loading_into(world):
        @on("ready")
        @system(stage="input")
        def record(world, event=None):
            pass

    assert world.scheduler.get("record").fn is record
    assert world.events.handlers["ready"][0].fn is record
    assert record.__sim_system__.stage == "input"
    assert record.__sim_handlers__[0].event == "ready"


def test_dispatch_orders_specific_before_wildcard_and_counts_events_not_callbacks():
    world = World()
    seen = []
    for topic, name, order in [("ready", "late", 4), ("ready", "first", 0),
                               ("ready", "tie", 0), ("*", "wildcard", -100)]:
        world.events.add_handler(HandlerDef(
            topic, lambda w, e, name=name: seen.append((e.number, name)), order=order,
        ))
    world.events.emit("ready", number=1)
    world.events.emit("ready", number=2)
    assert world.events.dispatch() == 2
    assert seen == [(number, name) for number in (1, 2)
                    for name in ("first", "tie", "late", "wildcard")]
    assert world.events.dispatched == 2 and not world.events.queue
    assert world.events.dispatch() == 0 and world.events.dispatched == 2
    assert (world.tick, world.time) == (0, 0)


def test_dispatch_counts_and_drops_unhandled_events():
    bus = World().events
    bus.emit("unknown")
    bus.emit("also_unknown")
    assert bus.dispatch() == 2 and bus.dispatched == 2
    assert not bus.queue and bus.handlers == {}


def test_handler_emissions_join_the_same_dispatch_after_existing_pending_events():
    world = World()
    seen = []

    def receive(w, event):
        seen.append(event.number)
        if event.number == 1:
            w.events.emit("ready", number=3)

    world.events.add_handler(HandlerDef("ready", receive))
    world.events.emit("ready", number=1)
    world.events.emit("ready", number=2)
    assert world.events.dispatch() == 3
    assert seen == [1, 2, 3] and not world.events.queue


@pytest.mark.parametrize("topic", ["ready", "*"])
def test_single_group_handler_registration_during_dispatch_affects_the_next_event(topic):
    world = World()
    seen = []

    def install(w, event):
        seen.append(("installer", event.number))
        if event.number == 1:
            w.events.add_handler(HandlerDef(
                topic, lambda w, e: seen.append(("added", e.number)), order=-1,
            ))

    world.events.add_handler(HandlerDef(topic, install))
    world.events.emit("ready", number=1)
    world.events.emit("ready", number=2)
    assert world.events.dispatch() == 2
    assert seen == [("installer", 1), ("added", 2), ("installer", 2)]


def test_both_handler_groups_are_snapshotted_before_the_first_callback():
    world = World()
    seen = []

    def change(w, event):
        seen.append(("specific", event.number))
        if event.number == 1:
            w.events.handlers["*"].clear()
            w.events.add_handler(HandlerDef("*", lambda w, e: seen.append(("new", e.number))))

    world.events.add_handler(HandlerDef("ready", change))
    world.events.add_handler(HandlerDef("*", lambda w, e: seen.append(("old", e.number))))
    world.events.emit("ready", number=1)
    world.events.emit("ready", number=2)
    assert world.events.dispatch() == 2
    assert seen == [("specific", 1), ("old", 1), ("specific", 2), ("new", 2)]


def test_dispatch_checks_module_gates_at_each_callback_and_always_runs_untagged_handlers():
    world = World()
    disabled = {"already_disabled"}
    world.module_enabled = lambda name: name not in disabled
    seen = []

    def disable_later(w, event):
        seen.append("untagged")
        disabled.add("disabled_later")

    world.events.add_handler(HandlerDef("ready", disable_later))
    for module in ["already_disabled", "enabled", "disabled_later"]:
        world.events.add_handler(HandlerDef(
            "ready", lambda w, e, module=module: seen.append(module), module=module,
        ))
    world.events.emit("ready")
    assert world.events.dispatch() == 1
    assert seen == ["untagged", "enabled"] and world.events.dispatched == 1


def test_tagged_handlers_run_before_the_module_service_is_available():
    world = World()
    seen = []
    world.events.add_handler(HandlerDef("ready", lambda w, e: seen.append(w), module="example"))
    world.events.emit("ready")
    assert world.events.dispatch() == 1 and seen == [world]


def test_all_disabled_handlers_still_count_as_a_drained_event():
    world = World()
    world.module_enabled = lambda name: False
    seen = []
    world.events.add_handler(HandlerDef("ready", lambda w, e: seen.append(e), module="disabled"))
    world.events.emit("ready")
    assert world.events.dispatch() == 1 and world.events.dispatched == 1
    assert seen == [] and not world.events.queue


def test_default_dispatch_limit_preserves_the_first_event_over_the_budget():
    bus = World().events
    for number in range(100_001):
        bus.emit("unhandled", number=number)
    with pytest.raises(RuntimeError, match="100000.*endless"):
        bus.dispatch()
    assert bus.dispatched == 100_000
    assert len(bus.queue) == 1 and bus.queue[0].number == 100_000
    assert bus.dispatch() == 1 and bus.dispatched == 100_001


def test_endless_handler_reemission_stops_at_the_supplied_limit():
    world = World()
    seen = []

    def repeat(w, event):
        seen.append(event.number)
        w.events.emit("again", number=event.number + 1)

    world.events.add_handler(HandlerDef("again", repeat))
    world.events.emit("again", number=1)
    with pytest.raises(RuntimeError, match="3.*endless"):
        world.events.dispatch(max_events=3)
    assert seen == [1, 2, 3] and world.events.dispatched == 3
    assert len(world.events.queue) == 1 and world.events.queue[0].number == 4


def test_exact_limit_succeeds_and_zero_budget_preserves_pending_events():
    bus = World().events
    assert bus.dispatch(max_events=0) == 0
    for _ in range(3):
        bus.emit("ready")
    assert bus.dispatch(max_events=3) == 3
    bus.emit("pending")
    with pytest.raises(RuntimeError, match="0.*endless"):
        bus.dispatch(max_events=0)
    assert len(bus.queue) == 1 and bus.queue[0].name == "pending"


@pytest.mark.parametrize("limit,error", [(-1, ValueError), (1.5, TypeError)])
def test_invalid_dispatch_budgets_fail_before_consuming_events(limit, error):
    bus = World().events
    bus.emit("ready")
    with pytest.raises(error):
        bus.dispatch(max_events=limit)
    assert len(bus.queue) == 1 and bus.dispatched == 0


def test_handler_failure_keeps_prior_counts_and_pending_events_without_rollback():
    world = World()
    error = ValueError("handler failed")
    seen = []

    def fail(w, event):
        seen.append("changed")
        raise error

    world.events.add_handler(HandlerDef("fail", fail))
    world.events.add_handler(HandlerDef("fail", lambda w, e: seen.append("later callback")))
    for name in ["unhandled", "fail", "pending"]:
        world.events.emit(name)
    with pytest.raises(ValueError) as caught:
        world.events.dispatch()
    assert caught.value is error and seen == ["changed"]
    assert world.events.dispatched == 1
    assert [event.name for event in world.events.queue] == ["pending"]
    assert world.events.dispatch() == 1 and world.events.dispatched == 2


def test_literal_star_topic_calls_each_wildcard_registration_once():
    world = World()
    seen = []
    world.events.add_handler(HandlerDef("*", lambda w, e: seen.append(e.name)))
    world.events.emit("*")
    assert world.events.dispatch() == 1 and seen == ["*"]


def test_world_on_binds_registration_once_and_restores_an_outer_loading_context():
    world, other = World(), World()
    world._current_module = "example"
    seen = []
    with loading_into(other):
        @world.on("ready", order=4)
        def receive(w, event):
            seen.append((w, event.value))

        assert active_world() is other
    assert active_world() is None and other.events.handlers == {}
    definition, = world.events.handlers["ready"]
    assert definition.fn is receive and definition.name == "receive"
    assert definition.order == 4 and definition.module == "example"
    assert receive.__sim_handlers__[0].module is None
    assert world.emit("ready", value=2) is None
    assert seen == [] and world.events.dispatch() == 1
    assert seen == [(world, 2)]


def test_world_register_accepts_stacked_handler_functions_and_raw_handler_definitions():
    world = World()
    seen = []

    @on("ready")
    @on("*")
    def receive(w, event):
        seen.append(("decorated", event.name))

    definition = HandlerDef("raw", lambda w, e: seen.append(("raw", e.name)))
    assert world.register(receive, definition) is world
    world.emit("ready")
    world.emit("raw")
    assert world.events.dispatch() == 2
    assert seen == [("decorated", "ready"), ("decorated", "ready"),
                    ("raw", "raw"), ("decorated", "raw")]
    assert world.events.handlers["raw"][0] is not definition


def test_world_register_keeps_both_system_and_handler_metadata_on_one_function():
    world = World()
    seen = []

    @system(stage="input")
    @on("ready")
    def receive(w, event=None):
        seen.append("system" if event is None else event.name)

    world.register(receive)
    world.emit("ready")
    world.step()
    assert seen == ["system", "ready"]
    assert world.scheduler.get("receive").fn is world.events.handlers["ready"][0].fn


def test_world_register_still_rejects_undecorated_functions():
    with pytest.raises(TypeError, match="register"):
        World().register(lambda w: None)
