"""Strong, detached state comparisons for editor verification."""

import json

import numpy as np
import pytest

from simworld import Brain, Position, World


def build():
    w = World(5, 3, seed=7, modules=("movement",))
    w.define_terrain("land", 0, fertility=1.0)
    w.fill_terrain("land")
    w.define_field("signal", initial=0.5, max=3)
    w.define_prefab("dot", {"Position": {"x": 1}})
    w.spawn(Position(1, 1), Brain.of(lambda w, e: None), name="first")
    w.spawn(Position(2, 1), name="second")
    w.resources["nested"] = {"a": [np.int64(1)], "b": np.array([1, 2], dtype=np.int16)}
    return w


def test_fingerprint_is_detached_canonical_and_excludes_policy_cache():
    from simworld.editor.state import world_fingerprint

    a, b = build(), build()
    b.resources["nested"] = dict(reversed(list(b.resources["nested"].items())))
    b._stores = dict(reversed(list(b._stores.items())))
    b.query("Appearance")  # Merely requesting a query can create an empty store.
    b.get(b.entities()[0], "Brain").get_policy()
    before = world_fingerprint(a)
    assert before == world_fingerprint(b)
    assert json.dumps(before, sort_keys=True) == json.dumps(world_fingerprint(b), sort_keys=True)
    b.resources["nested"]["a"].append(2)
    assert before != world_fingerprint(b)
    assert before == world_fingerprint(a)


@pytest.mark.parametrize("mutate", [
    lambda w: setattr(w.get(w.entities()[0], "Position"), "x", 2),
    lambda w: w.set_name(w.entities()[0], "renamed"),
    lambda w: w.spawn(), lambda w: w.despawn(w.entities()[0]),
    lambda w: w._alloc.free.append(99),
    lambda w: w.layers["signal"].data.__setitem__((0, 0), 0.75),
    lambda w: setattr(w.layers["signal"], "max", 10),
    lambda w: setattr(w.layers["signal"], "decay_rate", 0.1),
    lambda w: setattr(w.layers["signal"], "diffusion_rate", 0.1),
    lambda w: w.layers["signal"].props.update(note="changed"),
    lambda w: w.define_terrain("land", 0, move_cost=2),
    lambda w: w._prefabs["dot"]["Position"].update(x=2),
    lambda w: w.resources.update(note=[1, 2]),
    lambda w: w.rng.random(),
    lambda w: setattr(w.settings, "default_speed", 2),
    lambda w: setattr(w.modules["movement"], "enabled", False),
    lambda w: w.modules["movement"].options.update(note=3),
    lambda w: setattr(w._systems["brain_system"], "order", 4),
    lambda w: setattr(w._systems["brain_system"], "enabled", False),
    lambda w: setattr(w._systems["brain_system"], "stage", "late"),
    lambda w: setattr(w._systems["brain_system"], "every", 3),
    lambda w: setattr(w._systems["brain_system"], "module", "movement"),
])
def test_fingerprint_detects_simulation_state_changes(mutate):
    from simworld.editor.state import world_fingerprint

    w = build()
    before = world_fingerprint(w)
    mutate(w)
    assert world_fingerprint(w) != before


def test_array_dtype_shape_bytes_and_nonfinite_values_are_stable():
    from simworld.editor.state import world_fingerprint

    w = build()
    w.resources["nan"] = float("nan")
    before = world_fingerprint(w)
    assert before == world_fingerprint(w)
    w.resources["nested"]["b"] = np.array([1, 2], dtype=np.uint16)
    assert before != world_fingerprint(w)
    w.resources["nested"]["b"] = np.array([[1, 2]], dtype=np.int16)
    assert before != world_fingerprint(w)


def test_mixed_resource_keys_are_distinct_and_canonical():
    from simworld.editor.state import world_fingerprint

    a, b = build(), build()
    a.resources[7], a.resources["7"] = "integer", "text"
    b.resources["7"], b.resources[7] = "text", "integer"
    assert world_fingerprint(a) == world_fingerprint(b)
    b.resources[7] = "different"
    assert world_fingerprint(a) != world_fingerprint(b)
