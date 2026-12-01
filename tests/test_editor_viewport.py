import numpy as np
import pytest


@pytest.mark.parametrize("size", [(640, 480), (1, 1), (31, 3), (0, 0)])
def test_camera_roundtrip_y_down_pan_resize_and_rect(size):
    from simworld.editor.viewport import Camera
    camera = Camera(7, 9, 4, *size)
    for point in ((0, 0), (-2.5, 90), (7, 9)):
        assert camera.screen_to_world(*camera.world_to_screen(*point)) == pytest.approx(point)
    assert camera.world_to_screen(7, 10)[1] > camera.world_to_screen(7, 9)[1]
    camera.pan(8, -4)
    assert (camera.cx, camera.cy) == (5, 10)
    camera.resize(20, 10)
    assert camera.visible_rect() == (2.5, 8.75, 7.5, 11.25)


def test_camera_fit_and_zoom_anchor_at_limits():
    from simworld.editor.viewport import Camera, MIN_ZOOM, MAX_ZOOM
    camera = Camera(0, 0, width=800, height=200)
    camera.fit(100, 10)
    assert (camera.cx, camera.cy, camera.zoom) == (50, 5, 7.6)
    for factor, expected in ((1e9, MAX_ZOOM), (1e-9, MIN_ZOOM), (2, MIN_ZOOM * 2)):
        before = camera.screen_to_world(23, 70)
        camera.zoom_at(23, 70, factor)
        assert camera.zoom == expected
        assert camera.screen_to_world(23, 70) == pytest.approx(before)


@pytest.mark.parametrize("method,args", [("set_zoom", (float("nan"),)), ("zoom_at", (0, 0, 0)),
                                           ("fit", (0, 5)), ("resize", (-1, 5))])
def test_invalid_camera_inputs_reject(method, args):
    from simworld.editor.viewport import Camera
    with pytest.raises(ValueError):
        getattr(Camera(0, 0), method)(*args)


def test_viewport_cell_pick_nearest_radius_and_direct_position_sync():
    from simworld import World, Position, Appearance
    from simworld.editor.viewport import Viewport
    world, view = World(20, 10), Viewport(200, 100)
    view.camera.cx, view.camera.cy, view.camera.zoom = 10, 5, 10
    a = world.spawn(Position(3, 4), Appearance(size=5))
    b = world.spawn(Position(3.5, 4))
    assert view.cell_at(world, 35, 40) == (3, 4)
    assert view.cell_at(world, -1, 40) is None
    assert view.cell_at(world, 200, 40) is None
    assert view.pick(world, 34, 40) == b
    assert view.pick(world, 20, 40, tolerance_px=0) == a  # large marker
    world.get(b, Position).x = 8
    assert view.pick(world, 80, 40) == b
    assert view.pick(world, 190, 90) is None
    assert view.pick_rect(world, 90, 50, 20, 30) == sorted([a, b])


def test_drag_keeps_grab_offset_clamps_and_merges_exact_undo():
    from simworld import World, Position
    from simworld.editor import CommandStack
    from simworld.editor.viewport import Viewport
    from tests.editor_helpers import state
    world, view, history = World(10, 8), Viewport(100, 80), CommandStack()
    view.camera.cx, view.camera.cy, view.camera.zoom = 5, 4, 10
    entity = world.spawn(Position(2, 3))
    before = state(world)
    assert view.begin_drag(world, entity, 24, 33)
    history.execute(world, view.drag_command(world, 44, 53))
    assert (world.get(entity, Position).x, world.get(entity, Position).y) == pytest.approx((4, 5))
    history.execute(world, view.drag_command(world, 1000, -500))
    assert len(history) == 1
    assert world.get(entity, Position).x == pytest.approx(10 - 1e-6)
    assert world.get(entity, Position).y == 0
    after = state(world)
    history.undo(world)
    assert state(world) == before
    history.redo(world)
    assert state(world) == after
    view.end_drag()
    assert view.drag_command(world, 0, 0) is None
    world.despawn(entity)
    assert not view.begin_drag(world, entity, 0, 0)


@pytest.mark.parametrize("undefined", [99, -1])
def test_render_terrain_background_undefined_ids_and_alpha(undefined):
    from simworld import World
    from simworld.editor.viewport import Viewport, ViewportSettings
    world, view = World(2, 1), Viewport(4, 1)
    world.define_terrain("land", 0, color=(10, 20, 30))
    world.terrains.ensure_layer().data[:] = [[0, undefined]]
    view.camera.cx, view.camera.cy, view.camera.zoom = 1, 0.5, 1
    view.settings = ViewportSettings(show_grid=False)
    image = view.render(world, [])
    assert image.dtype == np.uint8 and image.shape == (1, 4, 4)
    assert image[0].tolist() == [[24, 24, 28, 255], [10, 20, 30, 255], [90, 0, 90, 255], [24, 24, 28, 255]]
    view.settings.show_terrain = False
    assert view.render(world, [])[0, 1, :3].tolist() == [40, 40, 40]


@pytest.mark.parametrize("size", [(0, 0), (0, 10), (10, 0), (1, 1), (19, 3)])
def test_render_tiny_empty_and_terrainless_views(size):
    from simworld import World
    from simworld.editor.viewport import Viewport
    view = Viewport(*size)
    view.camera.fit(3, 2)
    result = view.render(World(3, 2), [])
    assert result.shape == (size[1], size[0], 4)
    assert (result[..., 3] == 255).all()


def test_render_grid_threshold_markers_selection_and_visibility():
    from simworld import World, Position, Appearance
    from simworld.editor.viewport import Viewport
    world, view = World(2, 2), Viewport(40, 40)
    view.camera.cx, view.camera.cy, view.camera.zoom = 1, 1, 20
    entity = world.spawn(Position(1, 1), Appearance((200, 50, 30), 1))
    view.settings.show_grid = False
    plain = view.render(world, [])
    assert plain[20, 20, :3].tolist() == [200, 50, 30]
    selected = view.render(world, [entity])
    assert np.any(np.all(selected[..., :3] == view.settings.selection_color, axis=-1))
    view.settings.show_entities = False
    assert view.pick(world, 20, 20) is None
    assert view.pick_rect(world, 0, 0, 40, 40) == []
    view.settings.show_grid = True
    gridded = view.render(world, [])
    assert gridded[0, 0, 0] < 40
    view.settings.grid_min_px = 21
    assert view.render(world, [])[0, 0, 0] == 40


@pytest.mark.parametrize("ramp,first,last", [("gray", (0, 0, 0), (255, 255, 255)),
    ("heat", (0, 0, 0), (255, 255, 255)), ("viridis", (68, 1, 84), (253, 231, 37)),
    ("coolwarm", (59, 76, 192), (180, 4, 38))])
def test_overlay_ramp_endpoints_interpolation_and_detachment(ramp, first, last):
    from simworld.editor.viewport import ramp_lut
    lut = ramp_lut(ramp, 9)
    assert lut.shape == (9, 3) and lut.dtype == np.uint8
    assert tuple(lut[0]) == first and tuple(lut[-1]) == last
    lut[:] = 0
    assert tuple(ramp_lut(ramp, 9)[-1]) == last


def test_overlay_limits_opacity_background_and_vector_magnitude():
    from simworld import World
    from simworld.editor.viewport import Viewport, Overlay
    world, view = World(2, 1), Viewport(4, 1)
    view.camera.cx, view.camera.cy, view.camera.zoom = 1, 0.5, 1
    view.settings.show_grid = False
    layer = world.define_layer("signal", default=0, min=0, max=10)
    layer.data[:] = [[2, 8]]
    view.settings.overlays["signal"] = Overlay("signal", ramp="gray", opacity=1)
    image = view.render(world)
    assert image[0, 1:3, 0].tolist() == [51, 204]  # layer limits override data extrema
    overlay = view.settings.overlays["signal"]
    overlay.vmin, overlay.vmax, overlay.opacity = 2, 8, 0.5
    assert view.render(world)[0, 1:3, 0].tolist() == [20, 147]
    assert image[0, [0, 3], :3].tolist() == [[24, 24, 28], [24, 24, 28]]
    overlay.visible = False
    assert view.render(world)[0, 1:3, 0].tolist() == [40, 40]
    vector = world.define_layer("vector", dtype=np.int16, shape=(2, 2))
    vector.data[0, 0], vector.data[0, 1] = 0, 30000
    view.settings.overlays = {"vector": Overlay("vector", ramp="gray", opacity=1)}
    assert view.render(world)[0, 1:3, 0].tolist() == [0, 255]
    vector.data[:] = 3
    assert np.isfinite(view.render(world)).all()  # constant range


def test_overlay_does_not_cover_entity_or_selection_and_rejects_bad_options():
    from simworld import World, Position, Appearance
    from simworld.editor.viewport import Viewport, Overlay, ramp_lut
    world, view = World(2, 2), Viewport(40, 40)
    view.camera.cx, view.camera.cy, view.camera.zoom = 1, 1, 20
    world.define_layer("signal", default=1)
    entity = world.spawn(Position(1, 1), Appearance((200, 30, 80)))
    view.settings.overlays["signal"] = Overlay("signal", opacity=1)
    image = view.render(world, [entity])
    assert image[20, 20, :3].tolist() == [200, 30, 80]
    assert np.any(np.all(image[..., :3] == view.settings.selection_color, axis=-1))
    for options in ({"opacity": -1}, {"vmin": 3, "vmax": 2}, {"ramp": "missing"}):
        with pytest.raises(ValueError):
            Overlay("signal", **options)
    with pytest.raises(ValueError):
        ramp_lut("gray", 0)


def test_outside_selection_rectangle_and_extreme_zoom():
    from simworld import World, Position
    from simworld.editor.viewport import Viewport, MAX_ZOOM
    world, view = World(2, 2), Viewport(20, 20)
    view.camera.cx, view.camera.cy, view.camera.zoom = 1, 1, 10
    world.spawn(Position(0, 1))
    assert view.pick_rect(world, -20, 0, -10, 20) == []
    view.camera.zoom_at(10, 10, 1e308)
    assert view.camera.zoom == MAX_ZOOM


@pytest.mark.parametrize("centre", [(-2.5, 4.5), (8.5, 7.5), (18, 14), (25, 20)])
@pytest.mark.parametrize("radius", [0, 1, 4])
@pytest.mark.parametrize("ring", [False, True])
def test_marker_pixels_match_independent_circle_mask_at_image_edges(centre, radius, ring):
    from simworld.editor.viewport import Viewport
    image = np.full((15, 19, 4), 77, dtype=np.uint8)
    expected = image.copy()
    yy, xx = np.indices(image.shape[:2])
    distance = (xx - round(centre[0])) ** 2 + (yy - round(centre[1])) ** 2
    mask = distance <= radius ** 2
    if ring:
        mask &= distance > max(0, radius - 2) ** 2
    expected[mask, :3] = (91, 130, 250)
    Viewport._stamp(image, *centre, radius, (91, 130, 250), ring=ring)
    np.testing.assert_array_equal(image, expected)
