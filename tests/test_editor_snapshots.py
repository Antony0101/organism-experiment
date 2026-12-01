from copy import deepcopy

from simworld import Position
from tests.editor_helpers import build_demo, state


def test_snapshot_capture_is_readonly_and_detaches_mutable_data_and_rng():
    from simworld.editor.state import WorldSnapshot
    w = build_demo()
    w.resources["custom"] = {"items": [1]}
    before = state(w)
    snap = WorldSnapshot.capture(w)
    assert state(w) == before
    e = w.entities()[0]
    w.get(e, Position).x = 18
    w.layers["food"].data[:] = 9
    w.resources["custom"]["items"].append(2)
    w.settings.extra["new"] = 1
    w.rng.random(4)
    assert snap.stores["Position"][e].x == 2
    assert snap.resources["custom"] == {"items": [1]}
    assert snap.layers["food"].attrs["data"].max() == .5
    assert snap.settings["extra"] == {}
    assert snap.rng_state != w.rng.bit_generator.state


def test_snapshot_uncopyable_resources_are_explicit_shared_references():
    from simworld.editor.state import WorldSnapshot
    class Handle:
        def __deepcopy__(self, memo):
            raise TypeError("external handle")
    w = build_demo()
    handle = w.resources["external"] = Handle()
    snap = WorldSnapshot.capture(w)
    assert snap.resources["external"] is handle and snap.shared_resources == {"external"}


def test_snapshot_restore_in_place_rewinds_play_entities_arrays_rng_queues_and_counters():
    import numpy as np
    from simworld.editor.state import WorldSnapshot
    w = build_demo()
    w.resources["custom"] = {"items": [1]}
    w.actions.applied["old"] = 2
    layer, data = w.layers["food"], w.layers["food"].data
    store, settings = w._stores["Position"], w.settings
    before = state(w)
    snap = WorldSnapshot.capture(w)
    for _ in range(2):
        w.step()
        w.spawn(Position(17, 17), name="play-created")
        w.layers["food"].data[:] = 20
        w.layers["food"].tooltip = "changed"
        w.define_layer("play-layer")
        w.resources["custom"]["items"].append(2)
        w.resources["play-resource"] = 9
        w.settings.extra["play"] = 2
        w.resources["rng"] = np.random.Generator(np.random.MT19937(9))
        w.actions.applied["new"] = 5
        w.actions.rejected[("new", "bad")] = 3
        w.actions.queue.append((w.entities()[0], None))
        w.emit("play-event")
        w.commands.defer(lambda world: world.resources.update(leaked=True))
        w._dying.add(w.entities()[0])
        snap.restore(w)
        assert state(w) == before
        assert w._stores["Position"] is store and w.settings is settings
        assert w.resources["settings"] is settings
        assert w.layers["food"] is layer and layer.data is data
        assert not w.actions.queue and not w.events.queue and not w.commands._ops and not w._dying
        assert w.actions.applied == {"old": 2} and not w.actions.rejected
        assert "play-layer" not in w.layers and "play-resource" not in w.resources


def test_snapshot_restore_recovers_removed_layers_terrains_flags_and_cached_paths():
    from simworld.editor.state import WorldSnapshot
    w = build_demo()
    food = w.layers["food"]
    before = state(w)
    assert w.find_path((0, 0), (19, 19))
    snap = WorldSnapshot.capture(w)
    w.layers.pop("food")
    w.define_layer("food", default=99)
    w.define_terrain("land", 0, passable=False, fertility=0)
    assert not w.find_path((0, 0), (19, 19))
    w.modules["movement"].enabled = False
    w._systems["spatial_sync"].enabled = False
    w.get(w.entities()[0], Position).x = 18
    w.sync_spatial()
    snap.restore(w)
    assert state(w) == before and w.layers["food"] is food
    assert w.find_path((0, 0), (19, 19))
    assert w.terrains.by_name["land"] is w.terrains.by_id[0]
    assert w.nearby((2, 3), 0) == [w.entities()[0]]
