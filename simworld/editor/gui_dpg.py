"""Optional Dear PyGui application; all simulation/editing logic lives in session."""

from pathlib import Path
from dataclasses import replace
from time import monotonic
import traceback

import numpy as np

try:
    import dearpygui.dearpygui as dpg
except ImportError as exc:
    raise ImportError("The editor window needs Dear PyGui: pip install 'simworld[editor]'") from exc

from .gui_model import (DirtyFlags, FrameGate, SHORTCUTS, clamp_int, compute_layout, format_value, hierarchy_rows,
                        parse_text_value, rgba_to_texture)
from .errors import ValidationError
from .hierarchy import display_name
from .session import EditorSession, EDIT, PLAY, SPEEDS, TOOLS
from .viewport import Overlay
from .log import LEVELS

FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf", "C:/Windows/Fonts/segoeui.ttf", "/Library/Fonts/Arial.ttf",
)
__all__ = ["EditorApp", "open_target", "main"]
_CONTEXT_USED = False
ENTITY_PAYLOAD = "simworld_entity"
CONSOLE_LINES = 400
LOG_COLORS = {"debug": (150, 155, 165), "info": (215, 220, 230), "warning": (255, 205, 90), "error": (255, 115, 115)}


class EditorApp:
    """Own one DPG context in one process, and forward callbacks to a session."""

    def __init__(self, session=None, *, width=1600, height=900, font_size=15, title="simworld editor"):
        self.session = EditorSession() if session is None else session
        self.width, self.height = max(900, int(width)), max(560, int(height))
        self.font_size, self.base_title = font_size, title
        self.flags = DirtyFlags()
        self.gate = FrameGate()
        self._tex_size = (16, 16)
        self._texture_serial = 0
        self._texture = "vp_texture_0"
        self._wanted_size = (16, 16)
        self._last_frame = None
        self._last_slow_refresh = float("-inf")
        self._context = self._ready = False
        self._unsubscribe = []
        self._hier_filter = ""
        self._hier_items = {}
        self._palette_signature = None
        self._terrain_signature = None
        self._recent_signature = None
        self._plugin_signature = None
        self._plugin_items = {}
        self._pointer = None
        self._pointer_button = None
        self._buttons = (False, False)
        self._last_mouse = None
        self._hover = ""
        self._console_level, self._console_scroll = "info", 0
        self._fps = 0.

    def setup(self):
        global _CONTEXT_USED
        if self._ready:
            return self
        # Recreating DPG 2.3.1's native window/context in this process can crash
        # inside its renderer. Fail in Python before entering that native path.
        if _CONTEXT_USED:
            raise RuntimeError("Start a new process to reopen the editor window.")
        _CONTEXT_USED = True
        dpg.create_context()
        self._context = True
        try:
            dpg.configure_app(manual_callback_management=True)
            self._build_theme()
            dpg.create_viewport(title=self.base_title, width=self.width, height=self.height,
                                min_width=900, min_height=560, x_pos=0, y_pos=0, vsync=True)
            self._load_font()
            with dpg.texture_registry(tag="tex_reg"):
                dpg.add_dynamic_texture(16, 16, np.zeros(16 * 16 * 4, dtype=np.float32), tag=self._texture)
            self._build_menu()
            self._build_windows()
            self._build_toolbar()
            self._build_hierarchy()
            self._build_palette()
            self._build_console()
            from .gui_panels import InspectorView, WorldView, PrefabView, SchemaDialog
            self.inspector = InspectorView(self)
            self.world_view, self.prefab_view = WorldView(self), PrefabView(self)
            self.schema_dialog = SchemaDialog(self)
            self._build_handlers()
            dpg.setup_dearpygui()
            dpg.show_viewport()
            self._layout()
            dpg.set_viewport_resize_callback(self.act(self._layout))
            self._unsubscribe = [self.session.subscribe(self._on_topic), self.session.log.subscribe(self._on_log)]
            self._ready = True
            return self
        except BaseException:
            self.shutdown()
            raise

    def _build_theme(self):
        with dpg.theme(tag="app_theme"):
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_WindowBg, (27, 29, 34, 255))
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, (27, 29, 34, 255))
                dpg.add_theme_color(dpg.mvThemeCol_Button, (48, 63, 78, 255))
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 3)
                dpg.add_theme_style(dpg.mvStyleVar_WindowMinSize, 20, 20)
        dpg.bind_theme("app_theme")
        with dpg.theme(tag="flat_theme"):
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 6, 2)
        with dpg.theme(tag="viewport_theme"):
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 0, 0)
                dpg.add_theme_style(dpg.mvStyleVar_WindowBorderSize, 0)

    def _load_font(self):
        for path in FONT_CANDIDATES:
            if Path(path).is_file():
                with dpg.font_registry(tag="font_reg"):
                    font = dpg.add_font(path, self.font_size)
                dpg.bind_font(font)
                return

    def _build_menu(self):
        with dpg.viewport_menu_bar(tag="main_menu"):
            for label in ("File", "Edit", "Sim", "View", "Plugins", "Help"):
                with dpg.menu(label=label, tag="menu_" + label.lower()):
                    pass
        for label, tag, fn in (("Undo", "menu_undo", self.session.undo),
                               ("Redo", "menu_redo", self.session.redo)):
            dpg.add_menu_item(label=label, tag=tag, parent="menu_edit", callback=self.act(fn))
        for label, tag, fn in (("Play", "menu_play", self.cmd_play_pause),
                               ("Stop (restore)", "menu_stop", self.session.stop),
                               ("Step", "menu_step", self.session.step_once)):
            dpg.add_menu_item(label=label, tag=tag, parent="menu_sim", callback=self.act(fn))
        with dpg.menu(label="Speed", parent="menu_sim"):
            for speed in SPEEDS:
                dpg.add_menu_item(label=f"{speed:g}x", tag=f"menu_speed_{speed:g}", check=True,
                                  callback=self.act(lambda speed=speed: self.session.set_speed(speed)))
        dpg.add_menu_item(label="Frame world", parent="menu_view", callback=self.act(self.cmd_fit))
        for label, tag, fn in (("New scene...", "menu_new_scene", self.cmd_new_scene),
                               ("Open scene...", "menu_open_scene", self.cmd_open_scene),
                               ("Save", "menu_save", self.cmd_save),
                               ("Save as...", "menu_save_as", self.cmd_save_as),
                               ("New project...", "menu_new_project", self.cmd_new_project),
                               ("Open project...", "menu_open_project", self.cmd_open_project),
                               ("Quit", "menu_quit", self.cmd_quit)):
            dpg.add_menu_item(label=label, tag=tag, parent="menu_file", callback=self.act(fn))
        dpg.add_menu(label="Open recent", tag="menu_recent", parent="menu_file")
        dpg.add_menu_item(label="Store layers in a .npz sidecar", tag="menu_sidecar", parent="menu_file", check=True,
                          callback=self.cbv(self._set_layers_mode))
        dpg.add_menu_item(label="Define component...", tag="menu_define_component", parent="menu_edit",
                          callback=self.act(lambda: self.schema_dialog.show()))
        dpg.add_menu_item(label="Reload changed plugins", tag="menu_reload_changed", parent="menu_plugins",
                          callback=self.act(self.session.reload_changed_plugins))
        dpg.add_menu(label="Reload plugin", tag="menu_reload_plugin", parent="menu_plugins")
        dpg.add_menu_item(label="New plugin file...", tag="menu_new_plugin", parent="menu_plugins",
                          callback=self.act(self.cmd_new_plugin))
        dpg.add_menu_item(label="Keyboard shortcuts", tag="menu_shortcuts", parent="menu_help", callback=self.act(self.cmd_shortcuts))
        dpg.add_menu_item(label="About", tag="menu_about", parent="menu_help", callback=self.act(self.cmd_about))

    def cmd_new_plugin(self):
        if self.session.project is None:
            raise ValidationError("Open a project before creating a plugin file.")
        self.prompt("New plugin file", "Python module name (existing files are preserved)", "new_plugin", self._create_plugin)

    def _create_plugin(self, name):
        self.session._require_edit("create plugin files")
        if self.session.project is None:
            raise ValidationError("Open a project before creating a plugin file.")
        path = self.session.project.new_plugin_file(name)
        self.session.log.info(f"Created {path}. Reopen the project to load the new plugin.")
        return path

    def _refresh_plugin_controls(self):
        editing = self.session.mode == EDIT
        project = self.session.project is not None
        dpg.configure_item("menu_reload_changed", enabled=editing and project)
        dpg.configure_item("menu_new_plugin", enabled=editing and project)
        names = tuple(self.session.world.plugin_names())
        if names != self._plugin_signature:
            dpg.delete_item("menu_reload_plugin", children_only=True)
            self._plugin_items.clear()
            for index, name in enumerate(names):
                tag = self._plugin_items[name] = f"menu_reload_plugin_{index}"
                dpg.add_menu_item(label=name, tag=tag, parent="menu_reload_plugin",
                                  callback=self.act(lambda name=name: self.session.reload_plugin(name)))
            self._plugin_signature = names
        dpg.configure_item("menu_reload_plugin", enabled=editing and bool(names))
        for tag in self._plugin_items.values():
            dpg.configure_item(tag, enabled=editing)

    def cmd_shortcuts(self):
        with self._modal("Keyboard shortcuts", tag="shortcuts_dialog", width=min(680, self.width - 40)):
            dpg.add_text("Letter tools work over the viewport. Text fields retain their editing keys.", wrap=620)
            for key, description in SHORTCUTS:
                dpg.add_text(f"{key}  —  {description}", wrap=620)
            dpg.add_button(label="Close", tag="shortcuts_close", callback=self.act(lambda: dpg.delete_item("shortcuts_dialog")))
        dpg.configure_item("shortcuts_dialog", height=min(560, self.height - 150))

    def cmd_about(self):
        from .. import __version__
        with self._modal("About simworld", tag="about_dialog", width=440):
            dpg.add_text(f"simworld {__version__}\n2D simulation engine and scene editor\nDear PyGui {dpg.get_dearpygui_version()}",
                         tag="about_text", wrap=400)
            dpg.add_button(label="Close", tag="about_close", callback=self.act(lambda: dpg.delete_item("about_dialog")))

    def _modal(self, title, *, tag, width=440):
        if dpg.does_item_exist(tag):
            dpg.delete_item(tag)
        return dpg.window(label=title, tag=tag, modal=True, no_resize=True, width=width,
                          pos=(max(0, (self.width - width) // 2), 120))

    def _finish_dialog(self, tag, fn):
        item = dpg.get_alias_id(tag)
        result = fn()
        if dpg.does_item_exist(item):
            dpg.delete_item(item)
        return result

    def prompt(self, title, label, default, callback):
        with self._modal(title, tag="prompt_dialog", width=540):
            dpg.add_text(label, wrap=500)
            dpg.add_input_text(tag="prompt_value", default_value=str(default), width=-1, on_enter=True,
                callback=self.act(lambda: self._finish_dialog("prompt_dialog", lambda: callback(dpg.get_value("prompt_value")))))
            with dpg.group(horizontal=True):
                dpg.add_button(label="Apply", tag="prompt_apply", callback=self.act(
                    lambda: self._finish_dialog("prompt_dialog", lambda: callback(dpg.get_value("prompt_value")))))
                dpg.add_button(label="Cancel", tag="prompt_cancel", callback=self.act(lambda: dpg.delete_item("prompt_dialog")))
        dpg.focus_item("prompt_value")

    def confirm(self, message, callback):
        def discard():
            dpg.delete_item("confirm_dialog")
            callback()
        def save():
            dpg.delete_item("confirm_dialog")
            self.cmd_save(after=callback)
        with self._modal("Unsaved changes", tag="confirm_dialog"):
            dpg.add_text(message, wrap=400)
            if self.session.mode != EDIT:
                dpg.add_text("Cancel and press Stop to save, or discard these changes.", wrap=400)
            with dpg.group(horizontal=True):
                dpg.add_button(label="Save", tag="confirm_save", enabled=self.session.mode == EDIT, callback=self.act(save))
                dpg.add_button(label="Discard", tag="confirm_discard", callback=self.act(discard))
                dpg.add_button(label="Cancel", tag="confirm_cancel", callback=self.act(lambda: dpg.delete_item("confirm_dialog")))

    def _replace_scene(self, fn):
        if self.session.dirty:
            self.confirm(f"Save changes to {self.session.scene_name!r} before continuing?", fn)
        else:
            return fn()

    def cmd_new_scene(self):
        with self._modal("New scene", tag="new_scene_dialog"):
            for label, tag, value in (("Width", "new_width", 64), ("Height", "new_height", 64), ("Seed", "new_seed", 0)):
                dpg.add_input_text(label=label, tag=tag, default_value=str(value), width=180)
            dpg.add_button(label="Create", tag="new_scene_apply", callback=self.act(self._new_scene_apply))
            dpg.add_button(label="Cancel", tag="new_scene_cancel", callback=self.act(lambda: dpg.delete_item("new_scene_dialog")))

    def _new_scene_apply(self):
        width = clamp_int(dpg.get_value("new_width"), 1, 4096, 64)
        height = clamp_int(dpg.get_value("new_height"), 1, 4096, 64)
        seed = clamp_int(dpg.get_value("new_seed"), 0, 2**64 - 1, 0)
        self._finish_dialog("new_scene_dialog", lambda: self._replace_scene(lambda: self.session.new_scene(width, height, seed=seed)))

    def cmd_open_scene(self):
        self.prompt("Open scene", "Scene path (.scene.json or .gz)", self.session.scene_path or "",
                    lambda path: self._replace_scene(lambda: self.session.open_scene(self._path(path))))

    def cmd_new_project(self):
        self.prompt("New project", "New project folder", "",
                    lambda path: self._replace_scene(lambda: self.session.new_project(self._path(path))))

    def cmd_open_project(self):
        self.prompt("Open project", "Folder containing project.json", "",
                    lambda path: self._replace_scene(lambda: self.session.open_project(self._path(path))))

    @staticmethod
    def _path(text):
        if not text.strip():
            raise ValidationError("Choose a path before applying.")
        return Path(text).expanduser()

    def cmd_save(self, *, after=None):
        if self.session.scene_path is None:
            return self.cmd_save_as(after=after)
        self.session.save_scene()
        if after is not None:
            after()

    def cmd_save_as(self, *, after=None):
        default = self.session.scene_path or (self.session.project.scene_path(self.session.scene_name)
                  if self.session.project else self.session.scene_name + ".scene.json")
        def save(path):
            self.session.save_scene(self._path(path))
            if after is not None:
                after()
        self.prompt("Save scene as", "Scene destination path", default, save)

    def cmd_quit(self):
        self._replace_scene(dpg.stop_dearpygui)

    def _set_layers_mode(self, sidecar):
        if self.session.mode != EDIT:
            raise ValidationError("Press Stop before changing scene layer storage.")
        self.session.layers_mode = "sidecar" if sidecar else "embedded"
        self.flags.mark("toolbar")

    def _refresh_file_controls(self):
        for tag in ("menu_save", "menu_save_as", "menu_sidecar"):
            dpg.configure_item(tag, enabled=self.session.mode == EDIT)
        dpg.set_value("menu_sidecar", self.session.layers_mode == "sidecar")
        paths = tuple(self.session.recent.existing())
        if paths != self._recent_signature:
            dpg.delete_item("menu_recent", children_only=True)
            for path in paths:
                dpg.add_menu_item(label=str(path), parent="menu_recent",
                    callback=self.act(lambda path=path: self._replace_scene(lambda: self.session.open_scene(path))))
            dpg.configure_item("menu_recent", enabled=bool(paths))
            self._recent_signature = paths

    def _build_toolbar(self):
        for label, tag, fn in (("Play", "btn_play", self.cmd_play_pause),
                               ("Stop", "btn_stop", self.session.stop),
                               ("Step", "btn_step", self.session.step_once)):
            dpg.add_button(label=label, tag=tag, parent="toolbar_body", callback=self.act(fn))
        dpg.add_combo([f"{s:g}x" for s in SPEEDS], tag="combo_speed", parent="toolbar_body", width=68,
                      callback=self.cbv(lambda value: self.session.set_speed(float(value.rstrip("x")))))
        dpg.add_text("", tag="txt_tick", parent="toolbar_body")
        dpg.add_text("", tag="txt_mode", parent="toolbar_body")
        for tool in TOOLS:
            dpg.add_button(label=tool.title(), tag="btn_tool_" + tool, parent="toolbar_body",
                           callback=self.act(lambda tool=tool: self.session.set_tool(tool)))
        for label, tag, fn in (("Undo", "btn_undo", self.session.undo),
                               ("Redo", "btn_redo", self.session.redo), ("Frame", "btn_fit", self.cmd_fit)):
            dpg.add_button(label=label, tag=tag, parent="toolbar_body", callback=self.act(fn))

    def cmd_play_pause(self):
        if self.session.mode == PLAY:
            self.session.pause()
        else:
            self.session.play()

    def _refresh_toolbar(self):
        session = self.session
        editing = session.mode == EDIT
        label = "Pause" if session.mode == PLAY else "Play"
        for tag in ("btn_play", "menu_play"):
            dpg.configure_item(tag, label=label)
        for tag in ("btn_stop", "menu_stop"):
            dpg.configure_item(tag, enabled=not editing)
        dpg.set_value("combo_speed", f"{session.speed:g}x")
        dpg.set_value("txt_tick", f"tick {session.world.tick}")
        dpg.set_value("txt_mode", session.mode)
        for speed in SPEEDS:
            dpg.set_value(f"menu_speed_{speed:g}", session.speed == speed)
        for tool in TOOLS:
            dpg.configure_item("btn_tool_" + tool, label=("[" + tool.title() + "]") if session.tool == tool else tool.title())
        for action in ("undo", "redo"):
            enabled = editing and getattr(session.history, "can_" + action)
            dpg.configure_item("btn_" + action, enabled=enabled)
            detail = getattr(session.history, action + "_label")
            dpg.configure_item("menu_" + action, enabled=enabled,
                               label=action.title() + (f" {detail}" if detail else ""))
        self._refresh_hierarchy_controls()
        self._refresh_palette_controls()
        self.inspector.set_enabled()
        self.world_view.set_enabled()
        self.prefab_view.set_enabled()
        self._refresh_file_controls()
        self.schema_dialog.set_enabled()
        self._refresh_plugin_controls()

    def _build_hierarchy(self):
        dpg.add_input_text(tag="hier_filter", hint="Filter name or entity id", width=-1, parent="hier_controls",
                           callback=self.cbv(self._filter_hierarchy))
        with dpg.group(horizontal=True, parent="hier_controls"):
            for label, tag, fn in (("New", "hier_new", self.session.create_entity),
                                   ("Duplicate", "hier_duplicate", self.session.duplicate_entities),
                                   ("Delete", "hier_delete", self.session.delete_entities)):
                dpg.add_button(label=label, tag=tag, callback=self.act(fn))
        with dpg.group(horizontal=True, parent="hier_controls"):
            dpg.add_button(label="Rename", tag="hier_rename", callback=self.act(self.cmd_rename))
            dpg.add_button(label="Unparent", tag="hier_unparent", callback=self.act(self.cmd_unparent))
        dpg.add_text("", tag="hier_hidden", parent="hier_controls")
        for label, tag, fn in (("New entity", "menu_new_entity", self.session.create_entity),
                               ("Duplicate", "menu_duplicate", self.session.duplicate_entities),
                               ("Delete", "menu_delete", self.session.delete_entities),
                               ("Rename...", "menu_rename", self.cmd_rename)):
            dpg.add_menu_item(label=label, tag=tag, parent="menu_edit", callback=self.act(fn))

    def _refresh_hierarchy_controls(self):
        editing, selected = self.session.mode == EDIT, bool(self.session.selection)
        for tag in ("hier_new", "menu_new_entity"):
            if dpg.does_item_exist(tag):
                dpg.configure_item(tag, enabled=editing)
        for tag in ("hier_duplicate", "hier_delete", "hier_rename", "hier_unparent",
                    "menu_duplicate", "menu_delete", "menu_rename"):
            if dpg.does_item_exist(tag):
                dpg.configure_item(tag, enabled=editing and selected)

    def _filter_hierarchy(self, text):
        self._hier_filter = text
        self.flags.mark("hierarchy")

    def _select_hierarchy(self, sender, app_data=None, user_data=None):
        def select():
            entity = dpg.get_item_user_data(sender)
            if dpg.is_key_down(dpg.mvKey_LShift) or dpg.is_key_down(dpg.mvKey_RShift):
                self.session.toggle_select(entity)
            else:
                self.session.select(entity)
        return self._guarded(select)

    def _drop_hierarchy(self, sender, app_data=None, user_data=None):
        # DPG supplies None as callback user_data for drops; the target stores it.
        return self._guarded(lambda: self.session.reparent_entity(app_data, dpg.get_item_user_data(sender)))

    def _refresh_hierarchy(self):
        rows, hidden = hierarchy_rows(self.session.world, self._hier_filter)
        wanted = {row.entity for row in rows}
        for entity in list(self._hier_items):
            if entity not in wanted:
                dpg.delete_item(self._hier_items.pop(entity))
                dpg.delete_item(f"hier_handlers_{entity}")
        for row in rows:
            tag = self._hier_items.get(row.entity)
            if tag is None:
                tag = self._hier_items[row.entity] = f"hier_entity_{row.entity}"
                dpg.add_selectable(tag=tag, parent="hier_list", user_data=row.entity,
                                   payload_type=ENTITY_PAYLOAD, callback=self._select_hierarchy,
                                   drop_callback=self._drop_hierarchy)
                with dpg.drag_payload(parent=tag, drag_data=row.entity, payload_type=ENTITY_PAYLOAD):
                    dpg.add_text(row.label, tag=f"hier_drag_label_{row.entity}")
                with dpg.item_handler_registry(tag=f"hier_handlers_{row.entity}"):
                    dpg.add_item_double_clicked_handler(button=dpg.mvMouseButton_Left,
                        tag=f"hier_double_{row.entity}", callback=self.act(lambda entity=row.entity: self.cmd_rename(entity)))
                dpg.bind_item_handler_registry(tag, f"hier_handlers_{row.entity}")
            dpg.configure_item(tag, label=row.label, indent=row.depth * 14)
            dpg.set_value(f"hier_drag_label_{row.entity}", row.label)
            dpg.set_value(tag, row.entity in self.session.selection)
        if rows:
            dpg.reorder_items("hier_list", 1, [dpg.get_alias_id(self._hier_items[row.entity]) for row in rows])
        # Reorder the Python mapping too: callers see the same visible tree order.
        self._hier_items = {row.entity: self._hier_items[row.entity] for row in rows}
        dpg.set_value("hier_hidden", f"{hidden} more entities hidden" if hidden else "")
        self._refresh_hierarchy_controls()

    def cmd_unparent(self):
        with self.session.transaction("Unparent entities"):
            for entity in list(self.session.selection):
                self.session.reparent_entity(entity)

    def cmd_rename(self, entity=None):
        if self.session.mode != EDIT:
            raise ValidationError("Stop the simulation to rename entities.")
        entity = self.session.primary if entity is None else entity
        if entity is None:
            return
        self.session.world._alloc.check(entity)
        if dpg.does_item_exist("rename_dialog"):
            dpg.delete_item("rename_dialog")
        with dpg.window(label="Rename entity", tag="rename_dialog", modal=True, no_resize=True,
                        width=360, pos=(max(0, (self.width - 360) // 2), 120)):
            dpg.add_input_text(tag="rename_value", default_value=display_name(self.session.world, entity), width=-1,
                               on_enter=True, callback=self.act(lambda: self._commit_rename(entity)))
            with dpg.group(horizontal=True):
                dpg.add_button(label="Apply", tag="rename_apply", callback=self.act(lambda: self._commit_rename(entity)))
                dpg.add_button(label="Cancel", callback=self.act(lambda: dpg.delete_item("rename_dialog")))
        dpg.focus_item("rename_value")

    def _commit_rename(self, entity):
        self.session.rename_entity(entity, dpg.get_value("rename_value"))
        dpg.delete_item("rename_dialog")

    def _build_palette(self):
        dpg.add_combo([], label="Layer", tag="pal_layer", parent="pal_controls", width=150,
                      callback=self.cbv(self.session.set_active_layer))
        with dpg.group(horizontal=True, parent="pal_controls"):
            dpg.add_checkbox(label="Overlay", tag="pal_overlay", callback=self.cbv(lambda v: self._set_overlay(visible=v)))
            dpg.add_combo(["viridis", "heat", "gray", "coolwarm"], tag="pal_ramp", width=105,
                          callback=self.cbv(lambda v: self._set_overlay(ramp=v)))
        dpg.add_slider_float(label="Opacity", tag="pal_opacity", parent="pal_controls", width=150,
                             min_value=0, max_value=1, clamped=True,
                             callback=self.cbv(lambda v: self._set_overlay(opacity=v)))
        for label, tag, choices, field in (("Shape", "brush_shape", ("circle", "square"), "shape"),
                                           ("Mode", "brush_mode", ("set", "add", "erase"), "mode")):
            dpg.add_combo(choices, label=label, tag=tag, parent="pal_controls", width=150,
                          callback=self.cbv(lambda v, field=field: self._set_brush(**{field: v})))
        dpg.add_slider_float(label="Radius", tag="brush_radius", parent="pal_controls", width=150,
                             min_value=0, max_value=24, clamped=True,
                             callback=self.cbv(lambda v: self._set_brush(radius=v)))
        dpg.add_input_text(label="Value", tag="brush_value", parent="pal_controls", width=150, on_enter=True,
                           callback=self.cbv(self._set_brush_value))
        with dpg.tooltip("brush_value"):
            dpg.add_text("Number or JSON vector; terrain names also work. Press Enter to apply.")
        dpg.add_button(label="Fill whole layer", tag="pal_fill", parent="pal_controls", callback=self.act(self.cmd_fill))
        for label, field in (("Terrain", "terrain"), ("Entities", "entities"), ("Grid", "grid")):
            dpg.add_menu_item(label=label, tag="view_" + field, parent="menu_view", check=True,
                              callback=self.cbv(lambda v, field=field: self._set_view(field, v)))

    def _set_view(self, field, visible):
        setattr(self.session.viewport.settings, "show_" + field, bool(visible))
        self.flags.mark("palette", "viewport")
        self.gate.request()

    def _set_brush(self, **changes):
        brush = replace(self.session.brush, **changes)
        if "radius" in changes and not 0 <= brush.radius <= 24:
            raise ValidationError("Palette radius must be between 0 and 24.")
        self.session.end_stroke()
        self.session.brush = brush
        self.session.set_tool("paint")

    def _set_brush_value(self, text):
        terrains = self.session.world.terrains.by_name
        if self.session.active_layer == "terrain" and text.strip() in terrains:
            value = terrains[text.strip()].id
        else:
            value = parse_text_value("json", text)
        try:
            array = np.asarray(value)
            if array.dtype.kind not in "biuf" or not np.isfinite(array).all():
                raise ValueError("Use finite numbers or a numeric vector.")
            layer = self.session.world.layers.get(self.session.active_layer)
            if layer is not None:
                np.broadcast_to(array, layer.shape or ())
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValidationError(f"Invalid brush value: {exc}") from exc
        self._set_brush(value=value)

    def _set_overlay(self, *, layer=None, **changes):
        name = self.session.active_layer if layer is None else layer
        if not self._numeric_layer(name):
            raise ValidationError("Select a real numeric layer for the overlay.")
        overlays = self.session.viewport.settings.overlays
        old = overlays.get(name, Overlay(name, visible=False))
        overlays[name] = replace(old, **changes)
        self.flags.mark("palette", "world", "viewport")
        self.gate.request()

    def _palette_contents(self):
        return (tuple((name, layer.dtype.str, layer.shape) for name, layer in self.session.world.layers.items()),
                tuple((t.id, t.name, tuple(t.color)) for t in self.session.world.terrains.by_id.values()))

    def _numeric_layer(self, name):
        layer = self.session.world.layers.get(name)
        return layer is not None and layer.dtype.kind in "biuf"

    def _refresh_palette_controls(self):
        if dpg.does_item_exist("pal_fill"):
            valid = self._numeric_layer(self.session.active_layer)
            dpg.configure_item("pal_fill", enabled=self.session.mode == EDIT and valid)

    def _refresh_palette(self):
        session = self.session
        self._palette_signature = self._palette_contents()
        layers = list(session.world.layers)
        valid = session.active_layer in layers
        dpg.configure_item("pal_layer", items=layers, enabled=bool(layers))
        dpg.set_value("pal_layer", session.active_layer if valid else "")
        for field in ("shape", "mode", "radius"):
            dpg.set_value("brush_" + field, getattr(session.brush, field))
        if not dpg.is_item_active("brush_value"):
            value = session.brush.value
            if isinstance(value, (np.ndarray, np.generic)):
                value = value.tolist()
            dpg.set_value("brush_value", format_value("json", value))
        for name, spec in session.viewport.settings.overlays.items():
            if spec.visible and not self._numeric_layer(name):
                spec.visible = False
                session.log.warning(f"Overlay disabled for {name!r}: select a real numeric layer.")
        overlay = session.viewport.settings.overlays.get(session.active_layer)
        for tag in ("pal_overlay", "pal_ramp", "pal_opacity"):
            dpg.configure_item(tag, enabled=self._numeric_layer(session.active_layer))
        dpg.set_value("pal_overlay", overlay.visible if overlay else False)
        dpg.set_value("pal_ramp", overlay.ramp if overlay else "viridis")
        dpg.set_value("pal_opacity", overlay.opacity if overlay else .65)
        for field in ("terrain", "entities", "grid"):
            dpg.set_value("view_" + field, getattr(session.viewport.settings, "show_" + field))
        signature = self._palette_signature[1]
        if signature != self._terrain_signature:
            dpg.delete_item("pal_terrains", children_only=True)
            for index in range(0, len(signature), 2):
                with dpg.group(horizontal=True, parent="pal_terrains"):
                    for terrain_id, name, color in signature[index:index + 2]:
                        dpg.add_button(label=name, tag=f"terrain_{terrain_id}", width=110,
                                       callback=self.act(lambda name=name: self.session.set_active_terrain(name)))
                        with dpg.tooltip(f"terrain_{terrain_id}"):
                            dpg.add_text(f"{name}: id {terrain_id}", color=color)
            self._terrain_signature = signature
        for terrain_id, name, color in signature:
            # Switching layers preserves the brush, which may still hold a vector.
            selected = session.active_layer == "terrain" and np.isscalar(session.brush.value) and session.brush.value == terrain_id
            dpg.configure_item(f"terrain_{terrain_id}", label=("[" + name + "]") if selected else name,
                               enabled="terrain" in session.world.layers)
        self._refresh_palette_controls()

    def cmd_fill(self):
        world = self.session.world
        self.session.fill_region(0, 0, world.width, world.height)

    def _build_windows(self):
        flags = dict(no_move=True, no_resize=True, no_collapse=True, no_close=True,
                     no_bring_to_front_on_focus=True, no_saved_settings=True, min_size=(20, 20))
        with dpg.window(label="Toolbar", tag="win_toolbar", no_title_bar=True, no_scrollbar=True, **flags):
            dpg.add_group(tag="toolbar_body", horizontal=True)
        with dpg.window(label="Hierarchy", tag="win_hier", **flags):
            dpg.add_group(tag="hier_controls")
            dpg.add_group(tag="hier_list")
        with dpg.window(label="Palette", tag="win_palette", **flags):
            dpg.add_group(tag="pal_terrains")
            dpg.add_group(tag="pal_controls")
        with dpg.window(label="World view", tag="win_viewport", no_title_bar=True,
                        no_scrollbar=True, no_scroll_with_mouse=True, **flags):
            with dpg.group(tag="vp_body"):
                dpg.add_image(self._texture, tag="vp_image", width=16, height=16)
        with dpg.window(label="Console", tag="win_console", **flags):
            dpg.add_group(tag="console_controls")
            with dpg.child_window(tag="console_scroll", width=-1, height=-1, border=False):
                dpg.add_group(tag="console_list")
        with dpg.window(label="Properties", tag="win_right", **flags):
            with dpg.tab_bar(tag="right_tabs"):
                for label, tab, body in (("Inspector", "tab_insp", "insp_body"), ("World", "tab_world", "world_body"),
                                         ("Prefabs", "tab_prefabs", "prefab_body")):
                    with dpg.tab(label=label, tag=tab):
                        dpg.add_group(tag=body)
        with dpg.window(label="Status", tag="win_status", no_title_bar=True, no_scrollbar=True, **flags):
            with dpg.group(horizontal=True):
                dpg.add_text("", tag="status_msg")
                dpg.add_text("", tag="status_info")
        for tag in ("win_toolbar", "win_status"):
            dpg.bind_item_theme(tag, "flat_theme")
        dpg.bind_item_theme("win_viewport", "viewport_theme")

    def _layout(self):
        self.width, self.height = dpg.get_viewport_client_width(), dpg.get_viewport_client_height()
        self._rects = compute_layout(self.width, self.height)
        tags = {"toolbar": "win_toolbar", "hierarchy": "win_hier", "palette": "win_palette", "viewport": "win_viewport",
                "console": "win_console", "right": "win_right", "status": "win_status"}
        for panel, tag in tags.items():
            x, y, width, height = self._rects[panel]
            dpg.configure_item(tag, pos=(x, y), width=width, height=height)
        self._wanted_size = self._rects["viewport"][2:]
        dpg.configure_item("vp_image", width=self._wanted_size[0], height=self._wanted_size[1])

    def _on_topic(self, topic):
        self.flags.on_topic(topic)
        if topic == "mode":
            self.flags.mark("inspector", "world", "prefabs")
        if topic == "selection":
            self.flags.mark("prefabs")
        if topic == "world" and self._palette_signature != self._palette_contents():
            self.flags.mark("palette")
        if topic in ("world", "selection", "scene", "mode"):
            self.gate.request()

    def _on_log(self, entry):
        self.flags.mark("console")

    def _build_console(self):
        with dpg.group(horizontal=True, parent="console_controls"):
            dpg.add_combo(LEVELS, default_value=self._console_level, tag="console_level", width=100,
                          callback=self.cbv(self._set_console_level))
            dpg.add_button(label="Clear", tag="console_clear", callback=self.act(self._clear_console))
            dpg.add_checkbox(label="Auto-scroll", default_value=True, tag="console_auto")

    def _set_console_level(self, level):
        if level not in LEVELS:
            raise ValidationError("Choose a known console level.")
        self._console_level = level
        dpg.set_value("console_level", level)
        self.flags.mark("console")

    def _clear_console(self):
        self.session.log.clear()
        self.flags.mark("console")

    def _flush_console(self):
        if self._console_scroll:
            if dpg.get_value("console_auto"):
                dpg.set_y_scroll("console_scroll", dpg.get_y_scroll_max("console_scroll"))
            self._console_scroll -= 1
        if not self.flags.take("console"):
            return
        lines = [(line, entry.level) for entry in self.session.log.entries(self._console_level)
                 for line in entry.format().splitlines()]
        dpg.delete_item("console_list", children_only=True)
        for line, level in lines[-CONSOLE_LINES:]:
            dpg.add_text(line, parent="console_list", color=LOG_COLORS[level])
        # Native child content/scroll maxima settle over successive layouts.
        # Repeat the request so growth uses the new maximum, not the old one.
        self._console_scroll = 3 if lines else 0

    def _refresh_status(self):
        session = self.session
        message = f"{session.title} | {session.world.count()} entities"
        if self._hover:
            message += " | " + self._hover
        dpg.set_value("status_msg", message)
        dpg.set_value("status_info", f"zoom {session.viewport.camera.zoom:.2f} | {self._fps:.0f} fps")

    def _guarded(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            self.session.log.error(f"{type(exc).__name__}: {exc}")
            self.session.log.debug(traceback.format_exc())
            return None

    def act(self, fn):
        def callback(sender=None, app_data=None, user_data=None):
            return self._guarded(fn)
        return callback

    def cbv(self, fn):
        def callback(sender=None, app_data=None, user_data=None):
            return self._guarded(fn, app_data)
        return callback

    def cmd_fit(self):
        self.session.viewport.camera.fit(self.session.world.width, self.session.world.height)
        self.gate.request()

    def _build_handlers(self):
        with dpg.handler_registry(tag="input_handlers"):
            dpg.add_key_press_handler(callback=self.cbv(self._on_key))
            dpg.add_mouse_wheel_handler(callback=self.cbv(self._on_wheel))

    def _modal_open(self):
        return any(dpg.does_item_exist(tag) and dpg.is_item_shown(tag) for tag in (
            "prompt_dialog", "confirm_dialog", "new_scene_dialog", "rename_dialog", "world_define_dialog",
            "schema_dialog", "shortcuts_dialog", "about_dialog"))

    def _typing(self):
        item = dpg.get_focused_item()
        kinds = ("Input", "Drag", "Slider", "ColorEdit", "Combo")
        if item and dpg.does_item_exist(item) and any(part in dpg.get_item_info(item)["type"] for part in kinds):
            return True
        # DPG 2.3 can report a parent group as the focused item even while its
        # input has native text focus. Inspect control state on key dispatch;
        # the focused-item API alone would let Delete/Ctrl+D edit the world.
        for candidate in dpg.get_all_items():
            if any(part in dpg.get_item_info(candidate)["type"] for part in kinds):
                state = dpg.get_item_state(candidate)
                if state.get("active") or state.get("focused"):
                    return True
        return False

    @staticmethod
    def _shift():
        return dpg.is_key_down(dpg.mvKey_LShift) or dpg.is_key_down(dpg.mvKey_RShift)

    @staticmethod
    def _ctrl():
        return dpg.is_key_down(dpg.mvKey_LControl) or dpg.is_key_down(dpg.mvKey_RControl)

    def _viewport_point(self):
        origin, size = dpg.get_item_rect_min("vp_image"), dpg.get_item_rect_size("vp_image")
        if len(origin) < 2 or len(size) < 2 or min(size) <= 0:
            return (0., 0.), False
        x, y = dpg.get_mouse_pos(local=False)
        camera = self.session.viewport.camera
        point = ((x - origin[0]) * camera.width / size[0], (y - origin[1]) * camera.height / size[1])
        return point, dpg.is_item_hovered("vp_image")

    def _end_pointer(self):
        if self._pointer == "pointer":
            self.session.pointer_up()
        self._pointer = self._pointer_button = self._last_mouse = None

    def _poll_pointer(self):
        point, hovered = self._viewport_point()
        left, middle = (dpg.is_mouse_button_down(button) for button in (dpg.mvMouseButton_Left, dpg.mvMouseButton_Middle))
        pressed = (left and not self._buttons[0], middle and not self._buttons[1])
        self._buttons = (left, middle)
        self._hover = ""
        if self._modal_open():
            self._end_pointer()
            return
        if hovered:
            cell = self.session.viewport.cell_at(self.session.world, *point)
            self._hover = "outside the world"
            if cell is not None:
                x, y = cell
                layer = self.session.world.layers.get("terrain")
                terrain = self.session.world.terrains.by_id.get(int(layer.get(x, y))) if layer else None
                self._hover = f"cell ({x}, {y})" + (f" {terrain.name}" if terrain else "")
        if self._pointer is not None:
            held = middle if self._pointer_button == "middle" else left
            if not held:
                self._end_pointer()
            elif point != self._last_mouse:
                if self._pointer == "pan":
                    self.session.viewport.camera.pan(point[0] - self._last_mouse[0], point[1] - self._last_mouse[1])
                    self.gate.request()
                else:
                    self.session.pointer_move(*point)
                self._last_mouse = point
            return
        if not hovered:
            return
        if pressed[1] or pressed[0] and dpg.is_key_down(dpg.mvKey_Spacebar):
            self._pointer, self._pointer_button = "pan", "middle" if pressed[1] else "left"
            self._last_mouse = point
        elif pressed[0]:
            if self.session.mode != EDIT and self.session.tool in ("paint", "spawn"):
                self.session.log.warning("Stop the simulation (Stop button) to paint or spawn.")
                return
            self.session.pointer_down(*point, shift=self._shift())
            self._pointer, self._pointer_button, self._last_mouse = "pointer", "left", point

    def _on_wheel(self, delta):
        point, hovered = self._viewport_point()
        if hovered and not self._modal_open():
            self.session.viewport.camera.zoom_at(*point, 1.15 ** delta)
            self.gate.request()

    def _on_key(self, key):
        if self._modal_open():
            return
        shift, ctrl, typing = self._shift(), self._ctrl(), self._typing()
        if typing and key not in (dpg.mvKey_F5, dpg.mvKey_F10):
            return
        if ctrl:
            actions = {dpg.mvKey_Z: self.session.redo if shift else self.session.undo,
                       dpg.mvKey_Y: self.session.redo, dpg.mvKey_S: self.cmd_save_as if shift else self.cmd_save,
                       dpg.mvKey_N: self.cmd_new_scene, dpg.mvKey_O: self.cmd_open_scene,
                       dpg.mvKey_D: self.session.duplicate_entities}
        else:
            actions = {dpg.mvKey_F5: self.session.stop if shift else self.cmd_play_pause,
                       dpg.mvKey_F10: self.session.step_once, dpg.mvKey_F2: self.cmd_rename,
                       dpg.mvKey_Delete: self.session.delete_entities}
            if self._viewport_point()[1]:
                actions.update({dpg.mvKey_F: self.cmd_fit, dpg.mvKey_Q: lambda: self.session.set_tool("select"),
                                dpg.mvKey_B: lambda: self.session.set_tool("paint"), dpg.mvKey_P: lambda: self.session.set_tool("spawn")})
        action = actions.get(key)
        if action is not None:
            return self._guarded(action)

    def _ensure_texture(self, now):
        first = self._tex_size == (16, 16)
        wanted = self._wanted_size
        size = wanted if first and min(wanted) >= 16 and wanted != self._tex_size else self.gate.size_change(self._tex_size, wanted, now)
        if size is None:
            return
        old = self._texture
        self._texture_serial += 1
        new = f"vp_texture_{self._texture_serial}"
        dpg.add_dynamic_texture(*size, np.zeros(size[0] * size[1] * 4, dtype=np.float32), parent="tex_reg", tag=new)
        # The image releases its old reference before that texture is destroyed.
        dpg.configure_item("vp_image", texture_tag=new, width=size[0], height=size[1])
        dpg.delete_item(old)
        self._texture, self._tex_size = new, size
        self.session.viewport.resize(*size)
        if first:
            self.cmd_fit()
        self.gate.request()

    def _render_viewport(self, now):
        pixels = self.session.viewport.render(self.session.world, self.session.selection)
        dpg.set_value(self._texture, rgba_to_texture(pixels))
        self.gate.rendered(now)

    def _refresh_title(self):
        dpg.set_viewport_title(f"{self.base_title} — {self.session.title}")

    def _refresh_inspector(self):
        self.inspector.refresh()

    def _refresh_world(self):
        self.world_view.refresh()

    def _refresh_prefabs(self):
        self.prefab_view.refresh()

    def _refresh_if_dirty(self, panel):
        refresh = getattr(self, "_refresh_" + panel, None)
        if refresh is not None and self.flags.take(panel):
            refresh()
            return True
        return False

    def frame(self):
        if not self._ready:
            raise RuntimeError("Call setup() before rendering a frame.")
        dpg.run_callbacks(dpg.get_callback_queue())
        now = monotonic()
        elapsed = 0. if self._last_frame is None else max(0., now - self._last_frame)
        self._last_frame = now
        if elapsed > 0:
            self._fps = 1 / elapsed if not self._fps else self._fps * .9 + .1 / elapsed
        if self.session.mode == PLAY:
            self.session.advance(min(elapsed, .1))
        poll = getattr(self, "_poll_pointer", None)
        if poll is not None:
            self._guarded(poll)
        playing = self.session.mode == PLAY
        if not self._refresh_if_dirty("toolbar") and playing and dpg.does_item_exist("txt_tick"):
            dpg.set_value("txt_tick", f"tick {self.session.world.tick}")
        if not playing or now - self._last_slow_refresh >= .25:
            refreshed = [self._refresh_if_dirty(panel) for panel in ("hierarchy", "inspector", "world")]
            if any(refreshed):
                self._last_slow_refresh = now
        for panel in ("prefabs", "palette", "title"):
            self._refresh_if_dirty(panel)
        self._ensure_texture(now)
        if self.flags.take("viewport"):
            self.gate.request()
        if self.gate.should_render(now, playing):
            self._render_viewport(now)
        flush = getattr(self, "_flush_console", None)
        if flush is not None:
            flush()
        status = getattr(self, "_refresh_status", None)
        if status is not None:
            status()
        dpg.render_dearpygui_frame()

    def run(self, max_frames=None, on_frame=None):
        frames = 0
        try:
            self.setup()
            while dpg.is_dearpygui_running() and (max_frames is None or frames < max_frames):
                if on_frame is not None:
                    on_frame(self, frames)
                self.frame()
                frames += 1
        finally:
            self.shutdown()
        return frames

    def shutdown(self):
        self._end_pointer()
        for unsubscribe in reversed(self._unsubscribe):
            unsubscribe()
        self._unsubscribe.clear()
        self._ready = False
        if self._context:
            try:
                dpg.destroy_context()
            finally:
                self._context = False


def open_target(session, target):
    """Open a project directory or scene/world file in an existing session."""
    from .project import is_project
    path = Path(target).expanduser().resolve()
    if path.is_dir():
        if not is_project(path):
            raise ValidationError(f"Project directory has no project.json: {path}")
        session.open_project(path)
    elif path.is_file():
        session.open_scene(path)
    else:
        raise ValidationError(f"Target does not exist: {path}")
    return session


def main(argv=None):
    """Launch the editor, optionally opening a project or scene first."""
    import argparse
    import math
    from .errors import EditorError

    def size(value):
        try:
            width, height = map(int, value.lower().split("x"))
            if min(width, height) <= 0:
                raise ValueError
            return width, height
        except ValueError:
            raise argparse.ArgumentTypeError("size must be positive WIDTHxHEIGHT") from None

    def font(value):
        try:
            result = float(value)
            if not math.isfinite(result) or result <= 0:
                raise ValueError
            return result
        except ValueError:
            raise argparse.ArgumentTypeError("font size must be a positive number") from None

    parser = argparse.ArgumentParser(description="Edit a simworld scene or project.")
    parser.add_argument("target", nargs="?", help="project directory or scene/world file")
    parser.add_argument("--size", type=size, default=(1600, 900), metavar="WxH")
    parser.add_argument("--font-size", type=font, default=15, metavar="N")
    args = parser.parse_args(argv)
    session = EditorSession()
    if args.target is not None:
        try:
            open_target(session, args.target)
        except EditorError as exc:
            parser.error(str(exc))
    EditorApp(session, width=args.size[0], height=args.size[1], font_size=args.font_size).run()
    return 0
