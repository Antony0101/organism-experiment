"""Component JSON copies stay data-only, bounded and explicitly reference-aware."""

from copy import deepcopy
import json

import pytest

from simworld import Appearance, Brain, World, component, prop
from simworld.brains import BRAIN_FUNCTIONS, brain_function
from simworld.components import Parent
from simworld.editor.commands import CommandStack, SetFields
from simworld.editor.commands_inspector import MultiSetFields
from simworld.editor.component_clipboard import copy_component_data, parse_component_data, paste_component_command
from simworld.editor.errors import ValidationError
from simworld.registry import COMPONENTS
from tests.editor_helpers import state


def _text(name, data, document="document-a", **overrides):
    payload = {"format": "simworld-component", "version": 1, "component": name,
               "fields": data, "source_document_id": document}
    payload.update(overrides)
    return json.dumps(payload)


def test_appearance_json_roundtrip_is_one_bound_edit_and_keeps_exact_history():
    world = World(seed=42)
    source = world.spawn(Appearance((7, 8, 9), 4))
    target = world.spawn(Appearance())
    reference, before = world.get(target, Appearance), state(world)
    text = copy_component_data(world, source, Appearance, "document-a")
    payload = parse_component_data(text, Appearance)
    assert payload["fields"] == {"color": [7, 8, 9], "size": 4}
    assert payload["format"] == "simworld-component" and type(payload["version"]) is int
    assert state(world) == before
    command = paste_component_command(world, target, "Appearance", text, "document-b")
    assert isinstance(command, MultiSetFields)
    stack = CommandStack()
    stack.execute(world, command)
    after = state(world)
    assert len(stack) == 1 and reference.color == (7, 8, 9) and reference.size == 4
    stack.undo(world)
    assert state(world) == before and world.get(target, Appearance) is reference
    stack.redo(world)
    assert state(world) == after


def test_copy_and_paste_never_construct_defaults_or_share_mutable_data(clean_components):
    world = World(seed=6)
    calls = {"factory": 0, "constructor": 0}

    def factory():
        calls["factory"] += 1
        return {"items": [int(world.rng.integers(0, 1000))]}

    @component
    class ClipboardPayload:
        payload: dict = prop(default_factory=factory)
        runtime: int = prop(1, serialize=False)
        locked: int = prop(2, widget="readonly")

        def __post_init__(self):
            calls["constructor"] += 1

    source, target = world.spawn(ClipboardPayload()), world.spawn(ClipboardPayload())
    baseline, before = dict(calls), state(world)
    text = copy_component_data(world, source, "ClipboardPayload", "document-a")
    envelope = parse_component_data(text, "ClipboardPayload")
    assert set(envelope["fields"]) == {"payload"}
    envelope["fields"]["payload"]["items"].append(99)
    assert state(world) == before and calls == baseline
    stack = CommandStack()
    stack.execute(world, paste_component_command(world, target, "ClipboardPayload", text, "document-a"))
    a, b = world.get(source, "ClipboardPayload"), world.get(target, "ClipboardPayload")
    assert a.payload == b.payload and a.payload is not b.payload and a.payload["items"] is not b.payload["items"]
    stack.undo(world)
    stack.redo(world)
    assert calls == baseline


def test_references_clear_by_default_preserve_only_live_same_document_and_keep_full_precision(clean_components):
    @component
    class ClipboardReferences:
        inferred: "Entity" = 0
        explicit: int = prop(0, widget="entity")

    world = World()
    released = world.spawn()
    world.despawn(released)
    world._alloc.generations[0] = (1 << 30) + 1
    live = world.spawn()
    assert live > 2 ** 53
    source = world.spawn(ClipboardReferences(live, live))
    target = world.spawn(ClipboardReferences())
    text = copy_component_data(world, source, "ClipboardReferences", "document-a")
    assert parse_component_data(text, "ClipboardReferences")["fields"]["inferred"] == live
    cleared = paste_component_command(world, target, "ClipboardReferences", text, "document-b")
    assert cleared.values == {"inferred": 0, "explicit": 0}
    before = state(world)
    with pytest.raises(ValidationError, match="source document"):
        paste_component_command(world, target, "ClipboardReferences", text, "document-b", "preserve")
    stack = CommandStack()
    stack.execute(world, paste_component_command(world, target, "ClipboardReferences", text, "document-a", "preserve"))
    assert world.get(target, "ClipboardReferences").inferred == live
    stack.undo(world)
    assert state(world) == before
    world.despawn(live)
    with pytest.raises(ValidationError, match="not alive"):
        paste_component_command(world, target, "ClipboardReferences", text, "document-a", "preserve")
    assert paste_component_command(world, target, "ClipboardReferences", text, "document-a").values == {"inferred": 0, "explicit": 0}
    for raw in (1.0, True, "0", -1):
        with pytest.raises(ValidationError, match="integer ids"):
            paste_component_command(world, target, "ClipboardReferences", _text("ClipboardReferences", {"inferred": raw}), "document-a")


def test_parent_clear_and_preserve_use_hierarchy_validation_and_exact_instance_undo():
    world = World()
    root = world.spawn()
    source, target = world.spawn(Parent(root)), world.spawn(Parent(root))
    reference, store = world.get(target, Parent), world._stores["Parent"]
    text, before = copy_component_data(world, source, Parent, "document-a"), state(world)
    stack = CommandStack()
    stack.execute(world, paste_component_command(world, target, Parent, text, "document-a"))
    assert not world.has(target, Parent)
    stack.undo(world)
    assert state(world) == before and world.get(target, Parent) is reference and world._stores["Parent"] is store
    cycle = _text("Parent", {"entity": target})
    with pytest.raises(ValidationError, match="cycle"):
        paste_component_command(world, target, Parent, cycle, "document-a", "preserve")
    assert state(world) == before


def test_readonly_and_runtime_opaque_values_are_excluded_before_serialization(clean_components):
    @component
    class OpaqueClipboardExcluded:
        value: int = 7
        readonly: object = prop(default_factory=object, widget="readonly")
        runtime: object = prop(default_factory=object, serialize=False)

    world = World(seed=12)
    entity = world.spawn(OpaqueClipboardExcluded())
    instance = world.get(entity, "OpaqueClipboardExcluded")
    readonly, runtime = instance.readonly, instance.runtime
    rng, allocator = deepcopy(world.rng.bit_generator.state), deepcopy(world._alloc.to_dict())
    text = copy_component_data(world, entity, "OpaqueClipboardExcluded", "document-a")
    assert parse_component_data(text, "OpaqueClipboardExcluded")["fields"] == {"value": 7}
    assert instance.readonly is readonly and instance.runtime is runtime
    assert world.rng.bit_generator.state == rng and world._alloc.to_dict() == allocator


@pytest.mark.parametrize("change", [
    {"format": "other"}, {"version": True}, {"version": 1.0}, {"version": 2},
    {"component": "Position"}, {"fields": []}, {"source_document_id": 4}, {"extra": 1},
    {"fields": {"missing": 1}},
])
def test_invalid_envelopes_reject_before_history_or_mutation(change):
    world = World()
    entity = world.spawn(Appearance())
    before = state(world)
    with pytest.raises(ValidationError):
        paste_component_command(world, entity, Appearance, _text("Appearance", {"size": 3}, **change), "document-a")
    assert state(world) == before


@pytest.mark.parametrize("text", [
    "not JSON", "[]", "{}", '{"format":"simworld-component","format":"duplicate"}',
    _text("Appearance", {"size": float("nan")}),
    _text("Appearance", {"size": float("inf")}),
    _text("Appearance", {"size": 1}).replace('"size": 1', '"size": 1e999'),
    " " * (1024 * 1024 + 1), "\ud800",
])
def test_malformed_nonfinite_duplicate_and_oversized_text_is_rejected(text):
    with pytest.raises(ValidationError):
        parse_component_data(text, Appearance)


def test_runtime_readonly_and_bad_values_preserve_existing_redo(clean_components):
    @component
    class ClipboardRestricted:
        value: int = prop(1, min=0, max=5)
        runtime: int = prop(0, serialize=False)
        locked: int = prop(0, widget="readonly")

    world = World()
    entity = world.spawn(ClipboardRestricted())
    stack = CommandStack()
    stack.execute(world, SetFields(entity, "ClipboardRestricted", {"value": 3}))
    stack.undo(world)
    before, token = state(world), stack.token
    for fields in ({"runtime": 1}, {"locked": 1}, {"value": 9}, {"value": "2"}, {"value": True}):
        with pytest.raises(ValidationError):
            stack.execute(world, paste_component_command(world, entity, "ClipboardRestricted", _text("ClipboardRestricted", fields), "document-a"))
        assert state(world) == before and stack.token == token and stack.can_redo


def test_brain_copy_excludes_runtime_and_paste_undo_restores_actual_policy_cache():
    world = World(seed=8)
    source, target = world.spawn(Brain.of("random_walk", step=.5)), world.spawn(Brain.of("random_walk", step=0))
    brain = world.get(target, Brain)
    brain.get_policy()
    text, before = copy_component_data(world, source, Brain, "document-a"), state(world)
    assert set(parse_component_data(text, Brain)["fields"]) == {"kind", "params"}
    stack = CommandStack()
    stack.execute(world, paste_component_command(world, target, Brain, text, "document-a"))
    assert brain.policy is None and brain.get_policy().step == .5
    after = state(world)
    stack.undo(world)
    assert state(world) == before and brain.get_policy().step == 0
    stack.redo(world)
    assert state(world) == after and brain.get_policy().step == .5


def test_unregistered_callable_brain_refuses_copy_and_registered_name_roundtrips():
    world = World()
    function = lambda world, entity: None
    entity = world.spawn(Brain.of(function))
    rng = deepcopy(world.rng.bit_generator.state)
    with pytest.raises(ValidationError, match="Register callable brain functions"):
        copy_component_data(world, entity, Brain, "document-a")
    assert world.rng.bit_generator.state == rng
    try:
        brain_function("clipboard_function_probe")(function)
        world.get(entity, Brain).params = {"fn": "clipboard_function_probe"}
        text = copy_component_data(world, entity, Brain, "document-a")
        assert parse_component_data(text, Brain)["fields"] == {"kind": "callable", "params": {"fn": "clipboard_function_probe"}}
    finally:
        BRAIN_FUNCTIONS.unregister("clipboard_function_probe")
