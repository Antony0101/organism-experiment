import numpy as np
import pytest

from simworld.editor import ValidationError


@pytest.mark.parametrize("text", ["1, 2", "[1, 2]", "(1;2)", "1;2", "(1, 2,)"])
def test_sequence_parser_accepts_documented_spellings_and_roundtrips(text):
    from simworld.editor.gui_model import format_value, parse_text_value
    assert parse_text_value("tuple", text) == (1, 2)
    for kind, value in (("tuple", (1, 2)), ("vec2", (1.25, -2.5)), ("color", (10, 20, 255))):
        assert parse_text_value(kind, format_value(kind, value)) == value


@pytest.mark.parametrize("kind,text", [("tuple", "garbage"), ("tuple", "(1,2]"), ("tuple", "1,,2"),
    ("vec2", "1,2,3"), ("color", "1,2"), ("tuple", "nan,2"), ("tuple", "1e999,2"),
    ("list", "{}"), ("json", "{bad}"), ("json", "NaN"), ("json", '{"x":1e999}')])
def test_malformed_field_text_has_readable_validation_error(kind, text):
    from simworld.editor.gui_model import parse_text_value
    with pytest.raises(ValidationError):
        parse_text_value(kind, text)


def test_json_list_text_and_scalar_formatting():
    from simworld.editor.gui_model import format_value, parse_text_value
    for kind, value in (("list", [1, {"a": "世界"}]), ("json", {"a": [False, None, 2.5]})):
        assert parse_text_value(kind, format_value(kind, value)) == value
    assert format_value("float", 1.25) == "1.25"
    assert parse_text_value("text", "keep this text") == "keep this text"


def test_color_conversion_rounds_clamps_first_three_without_rescaling():
    from simworld.editor.gui_model import dpg_color_to_rgb
    assert dpg_color_to_rgb([-1., 20.7, 300., 100.]) == (0, 21, 255)
    assert dpg_color_to_rgb([0., 1., .5]) == (0, 1, 0)
    with pytest.raises(ValidationError):
        dpg_color_to_rgb([0, float("nan"), 2])


def test_rgba_texture_normalization_is_flat_contiguous_float32_and_detached():
    from simworld.editor.gui_model import rgba_to_texture
    pixels = np.arange(4 * 5 * 4, dtype=np.uint8).reshape(4, 5, 4)[:, ::-1]
    texture = rgba_to_texture(pixels)
    assert texture.shape == (80,) and texture.dtype == np.float32 and texture.flags.c_contiguous
    assert np.allclose(texture, pixels.reshape(-1) / 255)
    texture[:] = 0
    assert pixels.any()
    assert rgba_to_texture(np.array([[[0, 128, 255, 255]]], dtype=np.uint8)).tolist() == pytest.approx([0, 128 / 255, 1, 1])
    for bad in (np.zeros((4, 3)), np.zeros((4, 3, 3)), np.full((1, 1, 4), np.nan)):
        with pytest.raises(ValueError):
            rgba_to_texture(bad)


@pytest.mark.parametrize("size", [(1600, 900), (1280, 720), (800, 500), (100, 100)])
def test_layout_rectangles_are_positive_inside_and_viewport_abuts_sidebars(size):
    from simworld.editor.gui_model import compute_layout
    layout = compute_layout(*size)
    width, height = max(640, size[0]), max(420, size[1])
    assert set(layout) == {"toolbar", "hierarchy", "palette", "viewport", "console", "right", "status"}
    for x, y, w, h in layout.values():
        assert x >= 0 and y >= 0 and w > 0 and h > 0
        assert x + w <= width and y + h <= height
    x, y, w, h = layout["viewport"]
    assert x == layout["hierarchy"][2]
    assert x + w == layout["right"][0] and y == layout["hierarchy"][1]
    assert layout["console"][1] == y + h
    assert layout["toolbar"][3] == 36 and layout["status"][3] == 24


@pytest.mark.parametrize("topic,expected", [
    ("world", {"hierarchy", "inspector", "world", "prefabs", "viewport", "toolbar", "title"}),
    ("selection", {"hierarchy", "inspector", "viewport"}),
    ("mode", {"toolbar", "title", "viewport"}),
    ("scene", {"hierarchy", "inspector", "world", "prefabs", "palette", "viewport", "toolbar", "title"}),
    ("tool", {"palette", "toolbar"}),
])
def test_dirty_flags_topics_and_read_clear(topic, expected):
    from simworld.editor.gui_model import DirtyFlags, PANELS
    flags = DirtyFlags()
    assert all(flags.take(panel) for panel in PANELS)
    flags.on_topic(topic)
    assert {panel for panel in PANELS if flags.take(panel)} == expected
    assert not any(flags.take(panel) for panel in PANELS)
    flags.mark("console", "title")
    assert flags.take("console") and flags.take("title")


def test_hierarchy_rows_tree_filter_id_cap_and_hidden_count():
    from simworld import World
    from simworld.components import Parent
    from simworld.editor.gui_model import hierarchy_rows
    world = World()
    parent = world.spawn(name="Parent")
    child = world.spawn(Parent(parent), name="Child")
    other = world.spawn(name="Other child")
    rows, hidden = hierarchy_rows(world, limit=2)
    assert [(r.entity, r.depth) for r in rows] == [(parent, 0), (child, 1)] and hidden == 1
    rows, hidden = hierarchy_rows(world, "CHILD", limit=1)
    assert [(r.entity, r.depth) for r in rows] == [(child, 0)] and hidden == 1
    assert hierarchy_rows(world, str(other))[0][0].entity == other


def test_shortcuts_unique_described_and_clamp_int_fallback():
    from simworld.editor.gui_model import SHORTCUTS, clamp_int
    assert len(SHORTCUTS) == 18 and len({key for key, _ in SHORTCUTS}) == 18
    assert all(key and description for key, description in SHORTCUTS)
    assert clamp_int("9000", 1, 100, 8) == 100
    assert clamp_int("-9", 1, 100, 8) == 1
    assert clamp_int("garbage", 1, 100, 8) == 8


def test_frame_gate_static_dirty_and_play_rate_limit():
    from simworld.editor.gui_model import FrameGate
    gate = FrameGate(play_fps=20)
    assert gate.should_render(0, False)
    gate.rendered(0)
    assert not gate.should_render(1, False)
    gate.request()
    assert gate.should_render(.01, False)
    assert not gate.should_render(.01, True)  # dirty play frames still rate limited
    assert gate.should_render(.05, True)
    gate.rendered(.05)
    assert not gate.should_render(.06, True)
    assert gate.should_render(.10, True)


def test_frame_gate_size_stability_tiny_and_canceled_resize():
    from simworld.editor.gui_model import FrameGate
    gate = FrameGate(settle=.15)
    assert gate.size_change((100, 80), (200, 120), 0) is None
    assert gate.size_change((100, 80), (200, 120), .14) is None
    assert gate.size_change((100, 80), (200, 120), .15) == (200, 120)
    assert gate.size_change((200, 120), (210, 130), 1) is None
    assert gate.size_change((200, 120), (4, 4), 1.2) is None
    assert gate.size_change((200, 120), (210, 130), 1.3) is None
    assert gate.size_change((200, 120), (200, 120), 1.5) is None
    assert gate.size_change((200, 120), (210, 130), 1.6) is None
    assert gate.size_change((200, 120), (220, 140), 1.7) is None
    assert gate.size_change((200, 120), (220, 140), 1.86) == (220, 140)
