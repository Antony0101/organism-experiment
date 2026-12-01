import numpy as np
import pytest

from simworld import SimWorldError, World
from simworld.editor.commands import CommandStack
from simworld.editor.errors import ValidationError
from tests.editor_helpers import roundtrip, state


def test_paint_roundtrip_float_limits_and_stroke_merge():
    from simworld.editor.commands_world import Brush, PaintLayer
    w, stack = World(7, 3), CommandStack()
    layer = w.define_layer("heat", min=0, max=5)
    roundtrip(w, PaintLayer("heat", 2, 1, Brush(radius=1, value=3)))
    before = state(w)
    stack.execute(w, PaintLayer("heat", 2, 1, Brush(radius=1, value=3), stroke=1))
    stack.execute(w, PaintLayer("heat", 3, 1, Brush(radius=1, mode="add", value=4), stroke=1))
    assert len(stack) == 1 and layer.data.max() == 5
    after = state(w)
    stack.undo(w)
    assert state(w) == before
    stack.redo(w)
    assert state(w) == after
    token = stack.token
    stack.execute(w, PaintLayer("heat", -10, -10, Brush(radius=0)))
    assert stack.token == token


def test_integer_paint_rounds_clips_and_erase_uses_default():
    from simworld.editor.commands_world import Brush, PaintLayer
    w = World(7, 3)
    layer = w.define_layer("bytes", dtype="uint8", default=2)
    roundtrip(w, PaintLayer("bytes", .5, .5, Brush(radius=0, value=999)))
    stack = CommandStack()
    stack.execute(w, PaintLayer("bytes", .5, .5, Brush(radius=0, value=3.6)))
    assert layer.data[0, 0] == 4
    stack.execute(w, PaintLayer("bytes", .5, .5, Brush(radius=0, mode="erase")))
    assert layer.data[0, 0] == 2


def test_terrain_paint_resolves_names_and_invalidates_paths():
    from simworld.editor.commands_world import Brush, PaintLayer
    w = World(7, 3)
    w.define_terrain("land", 0, fertility=1)
    w.define_terrain("rock", 1, passable=False, fertility=0)
    w.fill_terrain("land")
    before = state(w)
    w.terrains.prop_grid("fertility")
    cached = w.terrains._prop_cache[("fertility", 0.0)]
    assert (2, 1) in w.find_path((0, 1), (6, 1))
    stack = CommandStack()
    stack.execute(w, PaintLayer("terrain", 2.5, 1.5, Brush(radius=0, value="rock")))
    assert not w.terrains.passable_grid()[1, 2]
    assert (2, 1) not in w.find_path((0, 1), (6, 1))
    assert w.terrains.prop_grid("fertility")[1, 2] == 0
    assert w.terrains._prop_cache[("fertility", 0.0)] is not cached
    stack.undo(w)
    assert state(w) == before
    with pytest.raises(SimWorldError):
        stack.execute(w, PaintLayer("terrain", 2, 1, Brush(value="unknown")))
    assert state(w) == before


def test_fill_rectangle_is_half_open_clipped_and_empty_is_noop():
    from simworld.editor.commands_world import FillLayerRegion
    w, stack = World(7, 3), CommandStack()
    layer = w.define_layer("v", shape=(2,))
    roundtrip(w, FillLayerRegion("v", -2, 1, 3, 10, [2, 3]))
    stack.execute(w, FillLayerRegion("v", -2, 1, 3, 10, [2, 3]))
    assert np.all(layer.data[1:, :3] == [2, 3]) and not layer.data[0].any()
    assert not layer.data[:, 3:].any()
    token = stack.token
    stack.execute(w, FillLayerRegion("v", 4, 2, 2, 1))
    assert stack.token == token


def test_define_layer_field_and_replacement_roundtrips_metadata_and_data():
    from simworld.editor.commands_world import DefineLayer
    w = World(7, 3)
    roundtrip(w, DefineLayer("temperature", default=2, tooltip="heat", shape=(2,)))
    roundtrip(w, DefineLayer("food", kind="field", max=3, regrow=.1))
    prior = w.define_layer("old", default=4, color=(1, 2, 3))
    prior.data[1, 2] = 8
    roundtrip(w, DefineLayer("old", default=9, replace=True))
    assert w.layers["old"] is prior and prior.data[1, 2] == 8
    before = state(w)
    with pytest.raises(SimWorldError):
        CommandStack().execute(w, DefineLayer("bad", kind="field", regrow=1))
    assert state(w) == before and "bad" not in w.layers


@pytest.mark.parametrize("attr,value", [("min", 2), ("max", 8), ("decay", .1), ("diffusion", .2), ("tooltip", "test"), ("color", [1, 2, 3]), ("props.regrow", .4)])
def test_layer_properties_roundtrip_without_clamping_existing_data(attr, value):
    from simworld.editor.commands_world import SetLayerProperty
    w = World(7, 3)
    layer = w.define_layer("heat", default=10)
    roundtrip(w, SetLayerProperty("heat", attr, value))
    assert np.all(layer.data == 10)


def test_layer_property_invalid_edits_noop_and_merge():
    from simworld.editor.commands_world import SetLayerProperty
    w, stack = World(), CommandStack()
    w.define_layer("v", min=0, max=5)
    before = state(w)
    for attr, value in [("typo", 2), ("min", 6), ("decay", -1), ("color", [1, 2]), ("props.x", float("nan"))]:
        with pytest.raises(ValidationError):
            stack.execute(w, SetLayerProperty("v", attr, value))
        assert state(w) == before
    stack.execute(w, SetLayerProperty("v", "max", 8))
    stack.execute(w, SetLayerProperty("v", "max", 10))
    assert len(stack) == 1 and w.layers["v"].max == 10
    stack.undo(w)
    assert state(w) == before


@pytest.mark.parametrize("dtype,value", [("int64", 2**53 + 1), ("uint64", 2**63 + 1)])
def test_large_integer_edits_preserve_low_bits_and_add_zero_is_noop(dtype, value):
    from simworld.editor.commands_world import Brush, FillLayerRegion, PaintLayer
    w, stack = World(2, 1), CommandStack()
    layer = w.define_layer("big", dtype=dtype, default=value)
    before = state(w)
    stack.execute(w, PaintLayer("big", .5, .5, Brush(radius=0, mode="add", value=0)))
    assert state(w) == before and not stack.can_undo
    roundtrip(w, FillLayerRegion("big", 0, 0, 1, 1, value + 2))
    assert layer.data[0, 0] == value
