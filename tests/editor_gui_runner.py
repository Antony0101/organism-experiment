"""Isolated real-window scenarios. Never import this in pytest's main process."""

import json
import os
from pathlib import Path
import socket
import sys


def check_display():
    display = os.environ.get("DISPLAY", "")
    if sys.platform.startswith("linux") and display.startswith(":"):
        number = display[1:].split(".")[0]
        # WSL can expose Xvfb through Linux's abstract socket while its shared
        # pathname directory is read-only. Xlib supports both transports.
        for address in (f"/tmp/.X11-unix/X{number}", f"\0/tmp/.X11-unix/X{number}"):
            try:
                with socket.socket(socket.AF_UNIX) as connection:
                    connection.connect(address)
                return
            except OSError as exc:
                last_error = exc
        print(f"SKIP: X display unavailable: {type(last_error).__name__}: {last_error}")
        raise SystemExit(77)


def probe():
    import dearpygui.dearpygui as dpg
    dpg.create_context()
    try:
        dpg.create_viewport(title="simworld GUI probe", width=320, height=240,
                            min_width=64, min_height=64, x_pos=0, y_pos=0)
        with dpg.window(label="Probe"):
            dpg.add_text("Checking the editor display")
        dpg.setup_dearpygui()
        dpg.show_viewport()
        for _ in range(5):
            dpg.render_dearpygui_frame()
        return {"probe": "pass", "frames": 5,
                "client_size": [dpg.get_viewport_client_width(), dpg.get_viewport_client_height()]}
    finally:
        dpg.destroy_context()


def lifecycle(folder):
    from simworld import World
    from simworld.editor import EditorSession
    from simworld.editor.scenes import RecentFiles
    from simworld.editor.gui_dpg import EditorApp
    session = EditorSession(World(8, 6), recent=RecentFiles(folder / "recent.json"))
    app = EditorApp(session, width=960, height=640)
    def fail():
        raise ValueError("callback check")
    def on_frame(app, frame):
        if frame == 0:
            app.act(fail)(None, None, None)
    frames = app.run(max_frames=5, on_frame=on_frame)
    assert frames == 5 and not app._context and not app._ready
    assert session.log.error_count == 1 and "callback check" in session.log.entries(min_level="error")[-1].message
    assert not session._listeners and not session.log._subscribers
    app.shutdown()
    for reopened in (app, EditorApp(session)):
        try:
            reopened.setup()
        except RuntimeError as exc:
            assert "new process" in str(exc)
        else:
            raise AssertionError("a second native context was allowed")
    return {"lifecycle": "pass", "frames": frames, "callback_errors": session.log.error_count}


def partial_setup(folder):
    from simworld.editor.gui_dpg import EditorApp
    def fail():
        raise ValueError("setup check")
    broken = EditorApp()
    broken._load_font = fail
    try:
        broken.setup()
    except ValueError:
        pass
    else:
        raise AssertionError("setup failure was lost")
    assert not broken._context and not broken._ready
    assert not broken.session._listeners and not broken.session.log._subscribers
    return {"partial_setup": "pass"}


def layout(folder):
    import dearpygui.dearpygui as dpg
    from simworld.editor import EditorSession
    from simworld.editor.scenes import RecentFiles
    from simworld.editor.gui_dpg import EditorApp
    from simworld.editor.gui_model import compute_layout
    session = EditorSession(recent=RecentFiles(folder / "recent.json"))
    app = EditorApp(session, width=1280, height=720)
    create_viewport = dpg.create_viewport
    requested = {}
    def create(**kwargs):
        requested.update(kwargs)
        return create_viewport(**kwargs)
    dpg.create_viewport = create
    try:
        app.setup()
        dpg.create_viewport = create_viewport
        app.frame()
        tags = {"toolbar": "win_toolbar", "hierarchy": "win_hier", "palette": "win_palette", "viewport": "win_viewport",
                "console": "win_console", "right": "win_right", "status": "win_status"}
        expected = compute_layout(dpg.get_viewport_client_width(), dpg.get_viewport_client_height())
        for panel, tag in tags.items():
            assert dpg.does_item_exist(tag), tag
            config = dpg.get_item_configuration(tag)
            x, y, width, height = expected[panel]
            assert dpg.get_item_pos(tag) == [x, y], (tag, dpg.get_item_pos(tag))
            assert (config["width"], config["height"]) == (width, height), (tag, config["width"], config["height"], expected[panel], app._rects)
            assert config["min_size"] == [20, 20]
        for tag in ("main_menu", "menu_file", "menu_edit", "menu_sim", "menu_view", "menu_plugins", "menu_help",
                    "right_tabs", "tab_insp", "insp_body", "tab_world", "world_body", "tab_prefabs", "prefab_body"):
            assert dpg.does_item_exist(tag), tag
        assert (requested["x_pos"], requested["y_pos"]) == (0, 0)
        return {"layout": "pass", "windows": len(tags), "viewport": expected["viewport"],
                "native_pos": dpg.get_viewport_pos()}
    finally:
        app.shutdown()


def texture(folder):
    import dearpygui.dearpygui as dpg
    from simworld.editor import EditorSession
    from simworld.editor.scenes import RecentFiles
    from simworld.editor.gui_dpg import EditorApp
    session = EditorSession(recent=RecentFiles(folder / "recent.json"))
    session.open_project(Path(__file__).resolve().parents[1] / "examples/projects/demo_project")
    app = EditorApp(session, width=1280, height=720)
    try:
        app.setup()
        assert app._tex_size == (16, 16)
        placeholder = app._texture
        for _ in range(3):
            app.frame()
        first_size = app._tex_size
        assert min(first_size) > 100 and not dpg.does_item_exist(placeholder)
        assert (session.viewport.camera.cx, session.viewport.camera.cy) == (48, 32)
        expected_zoom = min(first_size[0] / 96, first_size[1] / 64) * .95
        assert abs(session.viewport.camera.zoom - expected_zoom) < 1e-9
        pixels = dpg.get_value(app._texture)
        assert len(pixels) == first_size[0] * first_size[1] * 4
        assert min(pixels) >= 0 and max(pixels) <= 1
        screenshot = folder / "editor175.png"
        dpg.output_frame_buffer(str(screenshot))
        app.frame(); app.frame()
        assert screenshot.is_file()
        previous, center = app._texture, (session.viewport.camera.cx, session.viewport.camera.cy)
        app._wanted_size = (512, 300)
        app._ensure_texture(10)
        app._ensure_texture(10.14)
        assert app._texture == previous
        app._ensure_texture(10.16)
        assert app._tex_size == (512, 300) and not dpg.does_item_exist(previous)
        assert (session.viewport.camera.cx, session.viewport.camera.cy) == center
        return {"texture": "pass", "first_size": first_size, "final_size": app._tex_size, "screenshot": str(screenshot)}
    finally:
        app.shutdown()


def frame_loop(folder):
    import simworld.editor.gui_dpg as gui
    from simworld.editor import EditorSession
    from simworld.editor.scenes import RecentFiles
    from tests.editor_helpers import state
    session = EditorSession(recent=RecentFiles(folder / "recent.json"))
    session.open_project(Path(__file__).resolve().parents[1] / "examples/projects/demo_project")
    before = state(session.world)
    app = gui.EditorApp(session, width=1280, height=720)
    now, events, counts = [0.], [], {}
    old_clock = gui.monotonic
    gui.monotonic = lambda: now[0]
    def record(name):
        events.append(name)
        counts[name] = counts.get(name, 0) + 1
    for panel in ("toolbar", "hierarchy", "inspector", "world", "prefabs", "palette", "title"):
        setattr(app, "_refresh_" + panel, lambda panel=panel: record(panel))
    app._poll_pointer = lambda: record("pointer")
    app._flush_console = lambda: record("console")
    app._refresh_status = lambda: record("status")
    ensure, render, advance = app._ensure_texture, app._render_viewport, session.advance
    def texture_at(t):
        record("texture")
        return ensure(t)
    def render_at(t):
        record("render")
        return render(t)
    def advance_at(dt):
        record("advance")
        return advance(dt)
    app._ensure_texture, app._render_viewport, session.advance = texture_at, render_at, advance_at
    try:
        app.setup(); app.frame()
        assert events == ["pointer", "toolbar", "hierarchy", "inspector", "world", "prefabs", "palette", "title",
                          "texture", "render", "console", "status"], events
        events.clear(); now[0] = .01; app.frame()
        assert "render" not in events and "hierarchy" not in events
        session.play(); now[0] = .02; app.frame()
        events.clear(); now[0] = .06; app.frame()
        assert events[0:2] == ["advance", "pointer"] and session.world.tick > 0
        assert "hierarchy" not in events and "hierarchy" in app.flags._dirty
        events.clear(); now[0] = .30; app.frame()
        assert counts["hierarchy"] == 2 and "hierarchy" in events
        session.stop(); now[0] = .31; app.frame()
        assert state(session.world) == before
        rendered = counts["render"]
        now[0] = .32; app.frame()
        assert counts["render"] == rendered
        return {"frame_loop": "pass", "renders": rendered, "slow_refreshes": counts["hierarchy"]}
    finally:
        app.shutdown()
        gui.monotonic = old_clock


def workflow_smoke(folder):
    import time
    from simworld.editor import EditorSession
    from simworld.editor.scenes import RecentFiles
    from simworld.editor.gui_dpg import EditorApp
    from tests.editor_helpers import state
    session = EditorSession(recent=RecentFiles(folder / "recent.json"))
    session.open_project(Path(__file__).resolve().parents[1] / "examples/projects/demo_project")
    before, info = state(session.world), {}
    app = EditorApp(session, width=1280, height=720)
    def on_frame(app, frame):
        if frame == 25:
            session.play()
        if 25 <= frame < 60:
            time.sleep(.005)
        if frame == 59:
            info["played_tick"] = session.world.tick
        if frame == 60:
            session.stop()
        if frame == 62:
            info["stopped_tick"] = session.world.tick
            assert state(session.world) == before
            info["texture_size"] = app._tex_size
    frames = app.run(max_frames=65, on_frame=on_frame)
    assert info["played_tick"] > 0 and info["stopped_tick"] == 0
    assert session.world.count("Position") == 62 and session.log.error_count == 0
    return {"workflow": "pass", "frames": frames, **info}


def controls(folder):
    import dearpygui.dearpygui as dpg
    from simworld import World
    from simworld.editor import EditorSession
    from simworld.editor.scenes import RecentFiles
    from simworld.editor.gui_dpg import EditorApp
    from tests.editor_helpers import state
    session = EditorSession(World(12, 8), recent=RecentFiles(folder / "recent.json"))
    entity = session.create_entity(name="Actor", position=(2, 3))
    app = EditorApp(session, width=1280, height=720)
    def click(tag, value=None):
        dpg.get_item_callback(tag)(tag, value, None)
        app.frame()
    try:
        app.setup(); app.frame()
        assert dpg.get_item_configuration("btn_undo")["enabled"]
        assert "Create" in dpg.get_item_configuration("menu_undo")["label"]
        before = state(session.world)
        click("btn_play")
        assert session.mode == "play" and dpg.get_item_configuration("btn_play")["label"] == "Pause"
        assert not dpg.get_item_configuration("btn_undo")["enabled"]
        click("btn_play")
        assert session.mode == "paused" and dpg.get_item_configuration("btn_play")["label"] == "Play"
        tick = session.world.tick
        click("btn_step")
        assert session.world.tick == tick + 1 and "paused" in dpg.get_value("txt_mode")
        click("combo_speed", "4x")
        assert session.speed == 4
        click("menu_undo")  # Guard still applies if a stale/queued callback reaches a disabled control.
        assert "Stop" in session.log.entries(min_level="error")[-1].message
        click("menu_stop")
        assert state(session.world) == before and session.mode == "edit"
        for tool in ("paint", "spawn", "select"):
            click("btn_tool_" + tool)
            assert session.tool == tool
        click("btn_undo")
        assert not session.world.is_alive(entity)
        click("menu_redo")
        assert state(session.world) == before
        session.viewport.camera.cx = -100
        click("btn_fit")
        assert (session.viewport.camera.cx, session.viewport.camera.cy) == (6, 4)
        assert "tick" in dpg.get_value("txt_tick")
        return {"controls": "pass", "speed": session.speed, "errors": session.log.error_count}
    finally:
        app.shutdown()


def hierarchy(folder):
    import dearpygui.dearpygui as dpg
    from simworld import Position, World
    from simworld.editor import EditorSession
    from simworld.editor.hierarchy import parent_of
    from simworld.editor.scenes import RecentFiles
    from simworld.editor.gui_dpg import EditorApp
    from tests.editor_helpers import state
    session = EditorSession(World(12, 8), recent=RecentFiles(folder / "recent.json"))
    root = session.create_entity(name="Root")
    child = session.create_entity(name="Child")
    other = session.create_entity(name="Other")
    session.reparent_entity(child, root)
    app = EditorApp(session, width=1280, height=720)
    def click(tag, value=None):
        dpg.get_item_callback(tag)(tag, value, None)
        app.frame()
    def drop(entity, target):
        tag = app._hier_items[target]
        dpg.get_item_configuration(tag)["drop_callback"](tag, entity, None)
        app.frame()
    try:
        app.setup(); app.frame()
        row = app._hier_items[child]
        identity = dpg.get_alias_id(row)
        click(row, True)
        assert session.primary == child and dpg.get_alias_id(app._hier_items[child]) == identity, (
            session.selection, child, [entry.message for entry in session.log.entries(min_level="error")])
        before = state(session.world)
        drop(child, other)
        assert parent_of(session.world, child) == other
        click("btn_undo")
        assert state(session.world) == before
        drop(root, child)
        assert state(session.world) == before and session.log.error_count == 1
        click("hier_unparent")
        assert parent_of(session.world, child) is None
        click("btn_undo")
        assert state(session.world) == before
        click(f"hier_double_{child}", [0, identity])
        assert dpg.does_item_exist("rename_dialog")
        dpg.set_value("rename_value", "Renamed child")
        click("rename_apply")
        assert session.world.name_of(child) == "Renamed child"
        assert dpg.get_value(f"hier_drag_label_{child}") == "Renamed child"
        click("btn_undo")
        assert state(session.world) == before
        click("hier_duplicate")
        duplicate = session.primary
        assert duplicate not in (root, child, other)
        click("hier_delete")
        assert not session.world.is_alive(duplicate)
        click("hier_new")
        assert session.world.is_alive(session.primary)
        for index in range(405 - len(session.world.entities())):
            session.world.spawn(Position(), name=f"Extra {index}")
        session._emit("world"); app.frame()
        assert len(app._hier_items) == 400 and "5" in dpg.get_value("hier_hidden")
        click("hier_filter", str(child))
        assert list(app._hier_items) == [child]
        click("hier_filter", "rOoT")
        assert list(app._hier_items) == [root]
        app._drop_hierarchy("missing_row", child, None)
        assert session.log.error_count == 2  # A stale queued drop stays inside the callback guard.
        return {"hierarchy": "pass", "limit": 400, "errors": session.log.error_count}
    finally:
        app.shutdown()


def palette(folder):
    import dearpygui.dearpygui as dpg
    import numpy as np
    from simworld.editor import EditorSession
    from simworld.editor.scenes import RecentFiles
    from simworld.editor.gui_dpg import EditorApp
    from simworld.editor.commands_world import DefineLayer
    from simworld.editor.viewport import Overlay
    from tests.editor_helpers import state
    session = EditorSession(recent=RecentFiles(folder / "recent.json"))
    session.open_project(Path(__file__).resolve().parents[1] / "examples/projects/demo_project")
    app = EditorApp(session, width=1280, height=720)
    def click(tag, value=None):
        dpg.get_item_callback(tag)(tag, value, None)
        app.frame()
    try:
        app.setup(); app.frame()
        terrain = session.world.terrains.get("water")
        click(f"terrain_{terrain.id}")
        assert session.active_layer == "terrain" and session.tool == "paint" and session.brush.value == terrain.id
        click("brush_shape", "square"); click("brush_radius", 0.)
        before = state(session.world)
        session.paint_at(3.5, 4.5); session.end_stroke(); app.frame()
        assert session.world.layers["terrain"].get(3, 4) == terrain.id
        click("btn_undo")
        assert state(session.world) == before
        layer = next(name for name, layer in session.world.layers.items() if layer.kind == "field" and not layer.shape)
        click("pal_layer", layer); click("brush_mode", "set"); click("brush_value", "2.5")
        assert session.active_layer == layer and session.brush.value == 2.5
        before = state(session.world)
        click("pal_fill")
        assert np.all(session.world.layers[layer].data == 2.5)
        click("btn_undo")
        assert state(session.world) == before
        session.viewport.settings.overlays[layer] = Overlay(layer, ramp="heat", opacity=.3, vmin=-2, vmax=5)
        token = session.history.token
        click("pal_overlay", False); click("pal_overlay", True)
        overlay = session.viewport.settings.overlays[layer]
        assert (overlay.ramp, overlay.opacity, overlay.vmin, overlay.vmax) == ("heat", .3, -2, 5)
        click("pal_ramp", "gray"); click("pal_opacity", .4)
        assert overlay is not session.viewport.settings.overlays[layer]
        assert session.viewport.settings.overlays[layer].opacity == .4 and session.history.token == token
        previous = session.brush
        click("brush_value", "garbage")
        assert session.brush is previous and session.log.error_count == 1
        click("btn_play"); click("btn_play")
        assert not dpg.get_item_configuration("pal_fill")["enabled"]
        before = state(session.world)
        click("pal_fill")
        assert state(session.world) == before and session.log.error_count == 2
        click("btn_stop")
        session.execute(DefineLayer("velocity", default=(0., 0.), shape=(2,)))
        app.frame()
        assert "velocity" in dpg.get_item_configuration("pal_layer")["items"]
        click("pal_layer", "velocity"); click("brush_value", "[1, 2]")
        before = state(session.world)
        click("pal_fill")
        assert np.all(session.world.layers["velocity"].data == [1, 2])
        click("btn_undo")
        assert state(session.world) == before
        session.brush.value = np.array([1., 2.])
        session.set_tool("paint"); app.frame()
        click("pal_layer", "terrain")
        click(f"terrain_{terrain.id}")
        session.execute(DefineLayer("labels", dtype="U8", default="land"))
        app.frame(); click("pal_layer", "labels")
        assert not dpg.get_item_configuration("pal_overlay")["enabled"]
        assert not dpg.get_item_configuration("pal_fill")["enabled"]
        click("pal_overlay", True)
        assert session.log.error_count == 3
        session.execute(DefineLayer("labels", dtype=float, default=0, replace=True))
        app.frame(); click("pal_overlay", True)
        assert session.viewport.settings.overlays["labels"].visible
        session.execute(DefineLayer("labels", dtype="U8", default="land", replace=True))
        app.frame()
        assert not session.viewport.settings.overlays["labels"].visible
        click("pal_layer", layer)
        click("view_grid", False)
        assert not session.viewport.settings.show_grid
        screenshot = folder / "editor179.png"
        for _ in range(3):
            app.frame()
        dpg.output_frame_buffer(str(screenshot)); app.frame(); app.frame()
        assert screenshot.is_file()
        return {"palette": "pass", "errors": session.log.error_count, "screenshot": str(screenshot)}
    finally:
        app.shutdown()


def inspector_widgets(folder):
    import dearpygui.dearpygui as dpg
    from simworld import World, Position
    from simworld.registry import component, prop
    from simworld.editor import EditorSession
    from simworld.editor.scenes import RecentFiles
    from simworld.editor.gui_dpg import EditorApp
    from tests.editor_helpers import state
    @component
    class GuiFields:
        number: float = prop(1., min=0, max=5)
        count: int = 1
        flag: bool = False
        title: str = "initial"
        color: tuple = prop((20, 30, 40), widget="color")
        point: tuple = prop((0., 0.), widget="vec2")
        coords: tuple = (1, 2, 3)
        target: int = prop(0, widget="entity")
        choice: int = prop(2, choices=[2, 5])
        items: list = prop(default_factory=list)
        data: dict = prop(default_factory=dict)
        frozen: int = prop(9, widget="readonly")
    session = EditorSession(World(12, 8), recent=RecentFiles(folder / "recent.json"))
    other = session.world.spawn(Position(), name="Other")
    entity = session.create_entity([GuiFields()], name="Editable")
    app = EditorApp(session, width=1280, height=720)
    def edit(name, value):
        tag = app.inspector.widgets[("GuiFields", name)]
        dpg.get_item_callback(tag)(tag, value, None)
        app.frame()
    try:
        app.setup(); app.frame()
        assert len(app.inspector.widgets) >= 14
        before = state(session.world)
        for field, value in (("number", 20.), ("count", 4), ("flag", True), ("title", "changed"),
                             ("color", [100., 120., 140., 255.]), ("point", [3., 4., 0., 0.]),
                             ("coords", "4,5,6"), ("choice", "5"), ("items", '[1, "a"]'), ("data", '{"x":2}')):
            edit(field, value)
        comp = session.world.get(entity, GuiFields)
        edit("target", f"Other [{other}]")
        assert comp.target == other
        assert comp.number == 5 and comp.count == 4 and comp.flag and comp.choice == 5
        assert comp.color == (100, 120, 140) and comp.point == (3, 4) and comp.coords == (4, 5, 6)
        assert comp.items == [1, "a"] and comp.data == {"x": 2}
        assert dpg.get_item_info(app.inspector.widgets[("GuiFields", "frozen")])["type"].endswith("mvText")
        edit("data", "{bad}")
        assert comp.data == {"x": 2} and session.log.error_count == 1
        tag = app.inspector.widgets[("GuiFields", "title")]
        identity = dpg.get_alias_id(tag)
        dpg.focus_item("win_right"); app.frame()
        dpg.focus_item(tag); app.frame(); app.frame()
        dpg.set_value(tag, "unfinished draft")
        session.set_field(other, "Position", "x", 2)
        # A synthetic set_value isn't native typing: ImGui restores its input
        # buffer on render. Check the refresh boundary with genuine focus state.
        app._refresh_inspector()
        assert dpg.get_alias_id(tag) == identity and dpg.get_value(tag) == "unfinished draft", (dpg.get_item_state(tag), dpg.get_value(tag))
        dpg.focus_item("hier_filter"); app.frame()
        app.frame()
        assert dpg.get_value(tag) == "changed"
        session.select(entity); session.play(); app.frame()
        assert not dpg.get_item_configuration(tag)["enabled"]
        edit("count", 7)
        assert comp.count == 4 and session.log.error_count == 2
        session.stop(); app.frame()
        dpg.set_value("insp_add_component", "Appearance")
        dpg.get_item_callback("insp_add")("insp_add", None, None); app.frame()
        assert session.world.has(entity, "Appearance")
        dpg.get_item_callback("insp_remove_Appearance")("insp_remove_Appearance", None, None); app.frame()
        assert not session.world.has(entity, "Appearance")
        while len(session.history) > 1:
            session.undo()
        assert state(session.world) == before
        for _ in range(601 - len(session.world.entities())):
            session.world.spawn()
        app.flags.mark("inspector"); app.frame()
        target = app.inspector.widgets[("GuiFields", "target")]
        assert dpg.get_item_info(target)["type"].endswith("mvInputText")
        edit("target", str(other))
        assert session.world.get(entity, GuiFields).target == other
        session.undo()
        assert session.world.get(entity, GuiFields).target == 0
        return {"inspector": "pass", "kinds": 12, "errors": session.log.error_count}
    finally:
        app.shutdown()


def world_prefab_panels(folder):
    import dearpygui.dearpygui as dpg
    from simworld.editor import EditorSession
    from simworld.editor.scenes import RecentFiles
    from simworld.editor.gui_dpg import EditorApp
    from tests.editor_helpers import state
    session = EditorSession(recent=RecentFiles(folder / "recent.json"))
    session.open_project(Path(__file__).resolve().parents[1] / "examples/projects/demo_project")
    session.world.resources["counter"] = {"n": 1}
    app = EditorApp(session, width=1280, height=720)
    def click(tag, value=None):
        dpg.get_item_callback(tag)(tag, value, None); app.frame()
    def edit(key, value):
        click(app.world_view.widgets[key], value)
    def assert_display_order():
        tags = [app.world_view.widgets[("Systems", name, "enabled")] for name in app.world_view.system_order]
        ids = [dpg.get_alias_id(tag) for tag in tags]
        group = dpg.get_item_parent(tags[0])
        assert [item for item in dpg.get_item_children(group, 1) if item in ids] == ids
    try:
        app.setup(); app.frame()
        before = state(session.world)
        edit(("Settings", "dt", "value"), .5)
        assert session.world.dt == .5
        click("btn_undo"); assert state(session.world) == before
        layer = next(name for name, layer in session.world.layers.items() if layer.kind == "field")
        edit(("Layers", layer, "diffusion"), .2)
        assert session.world.layers[layer].diffusion_rate == .2
        click("btn_undo"); assert state(session.world) == before
        edit(("Terrain", "land", "move_cost"), 3.)
        assert session.world.terrains.get("land").move_cost == 3
        click("btn_undo"); assert state(session.world) == before
        edit(("Resources", "counter", "value"), '{"n":2}')
        assert session.world.resources["counter"] == {"n": 2}
        click("btn_undo"); assert state(session.world) == before
        module = next(iter(session.world.modules))
        edit(("Modules", module, "enabled"), False)
        assert not session.world.modules[module].enabled
        click("btn_undo"); assert state(session.world) == before
        system = session.world.scheduler.ordered()[-1].name
        edit(("Systems", system, "order"), -1000.)
        assert app.world_view.system_order == [s.name for s in session.world.scheduler.ordered()]
        assert_display_order()
        click("btn_undo"); assert state(session.world) == before
        click("btn_redo")
        assert app.world_view.system_order == [s.name for s in session.world.scheduler.ordered()]
        assert_display_order()
        click("btn_undo"); assert state(session.world) == before
        edit(("Systems", system, "enabled"), False)
        assert not session.world._systems[system].enabled
        click("btn_undo"); assert state(session.world) == before
        for kind, definition in (("layer", '{"name":"gui_signal", "default":0}'),
                                  ("terrain", '{"name":"gui_terrain", "id":9, "color":[1,2,3]}')):
            click("world_new_" + kind)
            dpg.set_value("world_definition", definition); click("world_define_apply")
            assert "gui_signal" in session.world.layers if kind == "layer" else "gui_terrain" in session.world.terrains.by_name
            click("btn_undo"); assert state(session.world) == before
        prefab = next(iter(session.world.prefabs))
        dpg.set_value("prefab_choice", prefab)
        click("prefab_spawn")
        spawned = session.primary
        assert session.world.is_alive(spawned)
        click("btn_undo"); assert state(session.world) == before
        session.select(session.world.entities()[0]); app.frame()
        dpg.set_value("prefab_capture_name", "captured_gui")
        click("prefab_capture")
        assert "captured_gui" in session.world.prefabs
        click("btn_undo"); assert state(session.world) == before
        session.play(); session.pause(); app.frame()
        assert not dpg.get_item_configuration("prefab_spawn")["enabled"]
        assert not dpg.get_item_configuration(app.world_view.widgets[("Settings", "dt", "value")])["enabled"]
        session.stop(); app.frame()
        return {"world_prefabs": "pass", "errors": session.log.error_count}
    finally:
        app.shutdown()


def file_dialogs(folder):
    import dearpygui.dearpygui as dpg
    from simworld.editor import EditorSession
    from simworld.editor.scenes import RecentFiles
    from simworld.editor.gui_dpg import EditorApp
    from tests.editor_helpers import state
    session = EditorSession(recent=RecentFiles(folder / "recent.json"))
    session.create_entity(name="Unsaved")
    app = EditorApp(session, width=1280, height=720)
    def click(tag, value=None):
        dpg.get_item_callback(tag)(tag, value, None); app.frame()
    try:
        app.setup(); app.frame()
        before, token = state(session.world), session.history.token
        click("menu_new_scene")
        dpg.set_value("new_width", "8"); dpg.set_value("new_height", "6")
        click("new_scene_apply")
        assert dpg.does_item_exist("confirm_dialog")
        click("confirm_cancel")
        assert state(session.world) == before and session.history.token == token
        click("menu_quit"); click("confirm_save")
        assert dpg.does_item_exist("prompt_dialog")
        click("prompt_cancel")
        assert dpg.is_dearpygui_running() and state(session.world) == before
        click("menu_sidecar", True); click("menu_save_as")
        dpg.set_value("prompt_value", " "); click("prompt_apply")
        assert dpg.does_item_exist("prompt_dialog") and state(session.world) == before
        path = folder / "saved.scene.json"
        dpg.set_value("prompt_value", str(path)); click("prompt_apply")
        assert path.is_file() and list(folder.glob("*.npz")) and not session.dirty
        assert dpg.get_item_children("menu_recent", 1)
        session.rename_entity(session.world.entities()[0], "Changed"); app.frame()
        before = state(session.world)
        click("menu_open_scene"); dpg.set_value("prompt_value", str(folder / "missing.scene.json"))
        click("prompt_apply"); click("confirm_discard")
        assert state(session.world) == before and session.log.error_count > 0
        click("menu_new_scene"); dpg.set_value("new_width", "8"); dpg.set_value("new_height", "6")
        click("new_scene_apply"); click("confirm_save")
        assert (session.world.width, session.world.height) == (8, 6)
        session.new_scene(4, 3)
        click("menu_open_scene"); dpg.set_value("prompt_value", str(path)); click("prompt_apply")
        assert session.world.name_of(session.world.entities()[0]) == "Changed"
        click("menu_new_project")
        before = state(session.world)
        cwd_files = {path.name for path in Path.cwd().iterdir()}
        dpg.set_value("prompt_value", " "); click("prompt_apply")
        assert {path.name for path in Path.cwd().iterdir()} == cwd_files
        assert state(session.world) == before and session.project is None
        project = folder / "project"
        dpg.set_value("prompt_value", str(project)); click("prompt_apply")
        assert session.project.root == project and (project / "project.json").is_file()
        click("menu_open_project"); dpg.set_value("prompt_value", str(project)); click("prompt_apply")
        assert session.project.root == project
        session.create_entity(); app.frame(); before = state(session.world)
        click("menu_quit"); click("confirm_cancel")
        assert dpg.is_dearpygui_running() and state(session.world) == before
        return {"files": "pass", "saved": path.is_file(), "errors": session.log.error_count}
    finally:
        app.shutdown()


def schema_dialog(folder):
    import dearpygui.dearpygui as dpg
    from simworld.editor import EditorSession
    from simworld.editor.scenes import RecentFiles
    from simworld.editor.gui_dpg import EditorApp
    from simworld.registry import COMPONENTS
    from tests.editor_helpers import state
    session = EditorSession(recent=RecentFiles(folder / "recent.json"))
    app = EditorApp(session, width=1280, height=720)
    def click(tag, value=None):
        dpg.get_item_callback(tag)(tag, value, None); app.frame()
    def field(row, attr, value):
        dpg.set_value(f"schema_field_{row}_{attr}", value)
    try:
        app.setup(); app.frame()
        before = state(session.world)
        click("menu_define_component")
        row = app.schema_dialog.rows[0]
        dpg.set_value("schema_name", "GuiStats")
        field(row, "name", "charge"); field(row, "default", "1")
        field(row, "min", "10"); field(row, "max", "5")
        click("schema_apply")
        assert dpg.get_value("schema_error") and "GuiStats" not in session.schemas.schemas
        field(row, "min", "0"); click("schema_apply")
        assert "GuiStats" in session.schemas.schemas
        click("btn_undo")
        assert "GuiStats" not in COMPONENTS and state(session.world) == before
        click("btn_redo")
        entity = session.create_entity(); session.add_component(entity, "GuiStats", {"charge": 2})
        app.frame(); before = state(session.world)
        click("menu_define_component"); click("schema_existing", "GuiStats")
        click("schema_add_field")
        row = app.schema_dialog.rows[-1]
        field(row, "name", "mood")
        click(f"schema_field_{row}_type", "choice")
        field(row, "choices", '["calm","busy"]'); field(row, "default", "calm")
        click("schema_apply")
        assert session.world.get(entity, "GuiStats").mood == "calm"
        assert session.world.get(entity, "GuiStats").charge == 2
        click("btn_undo"); assert state(session.world) == before
        click("btn_redo")
        click("menu_define_component"); click("schema_existing", "GuiStats"); click("schema_delete")
        assert "GuiStats" not in session.schemas.schemas and "GuiStats" not in session.world.components_of(entity)
        click("btn_undo")
        assert session.world.get(entity, "GuiStats").mood == "calm"
        click("menu_define_component"); click("schema_existing", "GuiStats")
        for kind, default in (("int", "7"), ("bool", "true"), ("str", "hello"), ("vec2", "2, 3"),
                               ("color", "10, 20, 30"), ("entity", str(2**60 + 7))):
            click("schema_add_field"); row = app.schema_dialog.rows[-1]
            field(row, "name", "value_" + kind)
            click(f"schema_field_{row}_type", kind); field(row, "default", default)
        assert dpg.get_item_configuration("schema_dialog")["height"] < app.height
        before_reference_default = (state(session.world), session.schemas.to_list(), session.history.token)
        original = session.world.get(entity, "GuiStats")
        info = COMPONENTS.get("GuiStats")
        click("schema_apply")
        assert "nonzero entity-reference defaults" in dpg.get_value("schema_error")
        assert (state(session.world), session.schemas.to_list(), session.history.token) == before_reference_default
        assert session.world.get(entity, "GuiStats") is original and COMPONENTS.get("GuiStats") is info
        # Entity-reference type defaults are portable only when cleared. The
        # rejected draft retains every typed field so correcting it can retry.
        field(row, "default", "0")
        click("schema_apply")
        comp = session.world.get(entity, "GuiStats")
        assert comp.value_int == 7 and comp.value_bool is True and comp.value_str == "hello"
        assert comp.value_vec2 == (2, 3) and comp.value_color == (10, 20, 30) and comp.value_entity == 0
        click("menu_define_component"); session.play(); session.pause(); app.frame()
        assert not dpg.get_item_configuration("schema_apply")["enabled"]
        click("schema_cancel"); session.stop(); app.frame()
        return {"schema": "pass", "errors": session.log.error_count}
    finally:
        app.shutdown()


def plugin_help_menus(folder):
    import dearpygui.dearpygui as dpg
    from simworld.editor import EditorSession
    from simworld.editor.scenes import RecentFiles
    from simworld.editor.gui_dpg import EditorApp
    from tests.editor_helpers import state
    session = EditorSession(recent=RecentFiles(folder / "recent.json"))
    session.new_project(folder / "project")
    source = 'from simworld import system\n@system\ndef probe(w):\n    w.resources["probe"] = 1\n'
    path = session.project.new_plugin_file("probe", source)
    session.project.load_plugins(session.world)
    session.create_entity()
    app = EditorApp(session, width=1280, height=720)
    def click(tag, value=None):
        dpg.get_item_callback(tag)(tag, value, None); app.frame()
    try:
        app.setup(); app.frame()
        path.write_text(source.replace("= 1", "= 2"))
        click("menu_reload_changed")
        assert session.project.changed_plugins(session.world) == []
        session.step_once()
        assert session.world.resources["probe"] == 2
        session.stop(); app.frame()
        before, token = state(session.world), session.history.token
        path.write_text("invalid syntax !")
        click(app._plugin_items["plugin:probe"])
        assert state(session.world) == before and session.history.token == token and session.log.error_count == 1
        assert session.log.entries(min_level="error")[-1].source == "plugin:probe"
        session.play(); session.pause(); app.frame()
        assert not dpg.get_item_configuration("menu_reload_changed")["enabled"]
        click(app._plugin_items["plugin:probe"])
        assert session.log.error_count == 2
        session.stop(); app.frame()
        click("menu_new_plugin"); dpg.set_value("prompt_value", "created"); click("prompt_apply")
        created = session.project.plugins_dir / "created.py"
        original = created.read_bytes()
        click("menu_new_plugin"); dpg.set_value("prompt_value", "created"); click("prompt_apply")
        assert created.read_bytes() == original and session.log.error_count == 3
        click("prompt_cancel")
        click("menu_shortcuts")
        assert dpg.does_item_exist("shortcuts_dialog")
        click("shortcuts_close"); click("menu_about")
        assert "simworld" in dpg.get_value("about_text")
        click("about_close")
        screenshot = folder / "editor184.png"
        session.select(session.world.entities()[0]); app.frame(); app.frame()
        dpg.output_frame_buffer(str(screenshot)); app.frame(); app.frame()
        return {"plugins_help": "pass", "errors": session.log.error_count, "screenshot": str(screenshot)}
    finally:
        app.shutdown()


def input_routing(folder):
    import dearpygui.dearpygui as dpg
    from simworld import World, Position
    from simworld.editor import EditorSession
    from simworld.editor.scenes import RecentFiles
    from simworld.editor.gui_dpg import EditorApp
    from tests.editor_helpers import state
    session = EditorSession(World(12, 8), recent=RecentFiles(folder / "recent.json"))
    first = session.create_entity(name="First", position=(3, 3))
    second = session.create_entity(name="Second", position=(8, 5))
    session.clear_selection()
    app = EditorApp(session, width=1280, height=720)
    sensors = {"mouse": [0., 0.], "buttons": set(), "keys": set(), "hover": True}
    original = {name: getattr(dpg, name) for name in ("get_mouse_pos", "is_mouse_button_down", "is_key_down", "is_item_hovered")}
    def point(x, y):
        sx, sy = session.viewport.camera.world_to_screen(x, y)
        ox, oy = dpg.get_item_rect_min("vp_image")
        sensors["mouse"] = [ox + sx, oy + sy]
    try:
        app.setup(); app.frame(); app.frame()
        dpg.get_mouse_pos = lambda **kw: sensors["mouse"]
        dpg.is_mouse_button_down = lambda button: button in sensors["buttons"]
        dpg.is_key_down = lambda key: key in sensors["keys"]
        dpg.is_item_hovered = lambda item: item == "vp_image" and sensors["hover"]
        point(3, 3); sensors["buttons"] = {dpg.mvMouseButton_Left}; app.frame()
        assert session.primary == first
        before = state(session.world)
        point(4, 3); app.frame()
        sensors["hover"] = False; point(5, 3); app.frame()
        sensors["buttons"] = set(); app.frame()
        assert abs(session.world.get(first, Position).x - 5) < 1e-9
        session.undo(); assert state(session.world) == before
        sensors["hover"] = True; point(8, 5)
        sensors["keys"] = {dpg.mvKey_LShift}; sensors["buttons"] = {dpg.mvMouseButton_Left}; app.frame()
        sensors["buttons"] = set(); app.frame()
        assert session.selection == [first, second]
        sensors["keys"] = set(); before = state(session.world)
        center = session.viewport.camera.cx
        sensors["buttons"] = {dpg.mvMouseButton_Middle}; app.frame()
        sensors["mouse"][0] += 20; app.frame()
        sensors["buttons"] = set(); app.frame()
        assert session.viewport.camera.cx != center and state(session.world) == before
        center = session.viewport.camera.cx
        sensors["keys"] = {dpg.mvKey_Spacebar}; sensors["buttons"] = {dpg.mvMouseButton_Left}; app.frame()
        sensors["mouse"][0] += 15; app.frame()
        sensors["buttons"] = set(); sensors["keys"] = set(); app.frame()
        assert session.viewport.camera.cx != center and state(session.world) == before
        point(4, 4); anchor = session.viewport.camera.screen_to_world(*app._viewport_point()[0])
        app._on_wheel(2)
        assert all(abs(a - b) < 1e-9 for a, b in zip(session.viewport.camera.screen_to_world(*app._viewport_point()[0]), anchor))
        sensors["keys"] = {dpg.mvKey_LControl}; app._on_key(dpg.mvKey_D)
        assert len(session.world.entities()) == 4
        app._on_key(dpg.mvKey_Z)
        assert state(session.world) == before
        sensors["keys"] = set()
        typing = app._typing; app._typing = lambda: True
        app._on_key(dpg.mvKey_Delete)
        assert state(session.world) == before
        app._typing = typing
        app._on_key(dpg.mvKey_F)
        assert (session.viewport.camera.cx, session.viewport.camera.cy) == (6, 4)
        app.cmd_rename(first); app._on_key(dpg.mvKey_Delete)
        assert state(session.world) == before
        dpg.delete_item("rename_dialog")
        session.set_tool("paint"); session.step_once()
        sensors["buttons"] = {dpg.mvMouseButton_Left}; app.frame(); app.frame()
        sensors["buttons"] = set(); app.frame()
        assert len(session.log.entries(min_level="warning")) == 1
        session.stop()
        return {"input": "pass", "errors": session.log.error_count}
    finally:
        for name, fn in original.items():
            setattr(dpg, name, fn)
        app.shutdown()


def cli_launch(folder, project=False):
    import runpy
    from simworld import World
    from simworld.editor.scenes import save_scene
    from simworld.editor.project import ProjectManager
    from simworld.editor.gui_dpg import EditorApp
    target = folder / "launch.scene.json"
    save_scene(World(13, 9), target)
    if project:
        target = ProjectManager.create(folder / "project").root
    original = EditorApp.run
    observed = {}
    def limited(app):
        observed["frames"] = original(app, max_frames=5)
        observed["project"] = app.session.project is not None
        observed["size"] = [app.width, app.height]
        if not project:
            assert (app.session.world.width, app.session.world.height) == (13, 9)
    EditorApp.run = limited
    sys.argv = ["simworld-editor", str(target), "--size", "1000x640"]
    try:
        try:
            if project:
                runpy.run_path(str(Path(sys.executable).with_name("simworld-editor")), run_name="__main__")
            else:
                runpy.run_module("simworld.editor", run_name="__main__")
        except SystemExit as exc:
            assert exc.code == 0
    finally:
        EditorApp.run = original
    assert observed == {"frames": 5, "project": project, "size": [1000, 640]}
    return {"launch": "pass", **observed}


def native_focus(folder):
    import shutil
    from types import SimpleNamespace
    from examples.editor_capture import Capture
    from simworld import World, Position
    from simworld.editor import EditorSession
    from simworld.editor.gui_dpg import EditorApp
    from simworld.editor.scenes import RecentFiles
    if not shutil.which("xdotool"):
        print("SKIP: native focus regression requires xdotool")
        raise SystemExit(77)
    world = World(8, 6)
    entity = world.spawn(Position(2, 2), name="forager")
    session = EditorSession(world, recent=RecentFiles(folder / "recent.json"))
    app = EditorApp(session, width=1280, height=720, title="simworld native focus regression")
    try:
        app.setup()
        capture = Capture(app, SimpleNamespace(xdotool="xdotool", output=folder))
        capture.frames(15)
        capture.window = capture.xdo("search", "--onlyvisible", "--name", "^simworld native focus regression").splitlines()[-1]
        capture.xdo("windowfocus", "--sync", capture.window)
        capture.click(app._hier_items[entity])
        capture.type_text("hier_filter", "forager")
        assert capture.dpg.get_value("hier_filter") == "forager", (capture.dpg.get_value("hier_filter"), capture.dpg.get_item_state("hier_filter"))
        capture.hotkey("Delete")
        capture.hotkey("d", "ctrl")
        assert world.entities() == [entity], "text focus must block Delete and Ctrl+D"
        capture.click(point=capture.world_point(2, 2))
        capture.hotkey("Delete")
        assert world.count() == 0, "blurring the text input must restore shortcuts"
        return {"native_focus": "pass"}
    finally:
        app.shutdown()


def console_status(folder):
    import dearpygui.dearpygui as dpg
    from simworld.editor import EditorSession
    from simworld.editor.scenes import RecentFiles
    from simworld.editor.gui_dpg import EditorApp
    session = EditorSession(recent=RecentFiles(folder / "recent.json"))
    session.log.info("before startup")
    app = EditorApp(session, width=1280, height=720)
    def click(tag, value=None):
        dpg.get_item_callback(tag)(tag, value, None); app.frame()
    def lines():
        return [dpg.get_value(item) for item in dpg.get_item_children("console_list", 1)]
    try:
        app.setup(); app.frame(); app.frame()
        assert any("before startup" in line for line in lines())
        app.act(lambda: 1 / 0)()
        app.frame()
        assert any("ZeroDivisionError" in line for line in lines())
        click("console_level", "error")
        assert all("ERROR" in line for line in lines())
        # DPG accepts byte channels but reflects normalized float channels.
        color = dpg.get_item_configuration(dpg.get_item_children("console_list", 1)[0])["color"][:3]
        assert all(abs(actual - expected / 255) < 1e-6
                   for actual, expected in zip(color, (255, 115, 115))), color
        click("console_level", "info")
        for i in range(450):
            session.log.info(f"bounded line {i}")
        for _ in range(6):
            app.frame()
        assert len(lines()) == 400 and "bounded line 449" in lines()[-1]
        assert dpg.is_item_visible(dpg.get_item_children("console_list", 1)[-1]), "auto-scroll must reveal appended rows"
        session.log.info("\n".join(f"multiline {i}" for i in range(501)))
        for _ in range(6):
            app.frame()
        assert len(lines()) == 400 and lines()[-1] == "multiline 500"
        assert dpg.is_item_visible(dpg.get_item_children("console_list", 1)[-1]), "auto-scroll must reveal new rows"
        assert dpg.is_item_visible("console_level") and dpg.is_item_visible("console_clear")
        assert dpg.get_y_scroll("win_console") == 0
        dpg.set_value("console_auto", False); dpg.set_y_scroll("console_scroll", 0); app.frame()
        session.log.info("keep scroll position"); app.frame(); app.frame()
        assert dpg.get_y_scroll("console_scroll") == 0
        session.create_entity(name="Status entity"); app.frame()
        assert "1 entities" in dpg.get_value("status_msg") and "*" in dpg.get_viewport_title()
        assert "zoom" in dpg.get_value("status_info") and "fps" in dpg.get_value("status_info")
        click("console_clear")
        assert not lines() and len(session.log) == 0
        return {"console": "pass", "bound": 400}
    finally:
        app.shutdown()


if __name__ == "__main__":
    check_display()
    scenario = sys.argv[1]
    if scenario == "probe":
        result = probe()
    elif scenario == "lifecycle":
        result = lifecycle(Path(sys.argv[2]))
    elif scenario == "partial_setup":
        result = partial_setup(Path(sys.argv[2]))
    elif scenario == "layout":
        result = layout(Path(sys.argv[2]))
    elif scenario == "texture":
        result = texture(Path(sys.argv[2]))
    elif scenario == "frame_loop":
        result = frame_loop(Path(sys.argv[2]))
    elif scenario == "workflow":
        result = workflow_smoke(Path(sys.argv[2]))
    elif scenario == "controls":
        result = controls(Path(sys.argv[2]))
    elif scenario == "hierarchy":
        result = hierarchy(Path(sys.argv[2]))
    elif scenario == "palette":
        result = palette(Path(sys.argv[2]))
    elif scenario == "inspector":
        result = inspector_widgets(Path(sys.argv[2]))
    elif scenario == "world_prefabs":
        result = world_prefab_panels(Path(sys.argv[2]))
    elif scenario == "files":
        result = file_dialogs(Path(sys.argv[2]))
    elif scenario == "schema":
        result = schema_dialog(Path(sys.argv[2]))
    elif scenario == "plugins_help":
        result = plugin_help_menus(Path(sys.argv[2]))
    elif scenario == "input":
        result = input_routing(Path(sys.argv[2]))
    elif scenario == "console":
        result = console_status(Path(sys.argv[2]))
    elif scenario in ("cli_scene", "cli_project"):
        result = cli_launch(Path(sys.argv[2]), project=scenario == "cli_project")
    elif scenario == "native_focus":
        result = native_focus(Path(sys.argv[2]))
    else:
        raise ValueError(f"Unknown GUI scenario {sys.argv[1]!r}")
    print("SIMWORLD_GUI_RESULT=" + json.dumps(result))
