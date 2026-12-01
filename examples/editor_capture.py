"""Drive the real editor with held X11 input and record reproducible evidence.

Run with ``python examples/editor_capture.py`` after installing simworld[editor],
Xvfb, xauth and xdotool. Tools are found on PATH (or selected with the flags).
The parent launches a private xvfb-run display; --use-display uses an existing
isolated display instead. No callbacks, widget values or input sensors are
replaced by this harness. Only state inspection and application screenshots use
the Python API. Results are generated on every run, including failed runs.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
PENDING = "Capture has not completed; no previous PASS report applies to this run."
CHECKS = (
    "startup", "viewport click selection", "entity drag", "Ctrl+Z exact undo",
    "Ctrl+Y exact redo", "wheel zoom", "middle drag pan", "F frames world",
    "terrain palette selection", "paint stroke", "paint is one history step",
    "paint exact undo", "World tab", "Inspector tab and widgets", "F2 rename dialog",
    "rename text and apply", "rename exact undo", "hierarchy drag reparent",
    "reparent exact undo", "inspector numeric typing", "inspector exact undo",
    "Delete stays inside a focused text input", "Edit menu", "schema dialog opens",
    "Play advances ticks", "Stop restores exact state", "Open dialog typing",
    "failed Open reaches console", "final window remains responsive",
)
UNEXERCISED = (
    "Inspector widgets other than Position.x; color/vector/choice editing",
    "New terrain/layer, Save/Save As, New/Open project and recent-file menu entries",
    "Schema Apply/Delete and plugin reload/create menus",
    "Prefab spawning/capture, Shift multi-selection and cycle-rejected hierarchy drops",
    "Other window sizes, high-DPI scaling, hardware OpenGL, Windows and macOS",
)


def write_report(folder, checks, *, error=None, screenshots=()):
    folder.mkdir(parents=True, exist_ok=True)
    done = {row["name"] for row in checks}
    missing = [name for name in CHECKS if name not in done]
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "input": "Real xdotool X11 events: buttons/hotkeys held for six rendered frames; native text characters delivered between rendered frames",
        "display": os.environ.get("DISPLAY"), "checks": checks,
        "passed": sum(row["status"] == "PASS" for row in checks),
        "failed": sum(row["status"] == "FAIL" for row in checks),
        "unexercised_checks": missing, "unexercised_paths": list(UNEXERCISED),
        "screenshots": list(screenshots), "error": error,
    }
    result["ok"] = not error and not result["failed"] and not missing
    (folder / "editor_verification.json").write_text(json.dumps(result, indent=2) + "\n")
    lines = ["simworld real-input GUI verification", "Generated: " + result["generated_at"],
             result["input"], f"Result: {result['passed']}/{len(CHECKS)} PASS", ""]
    lines += [f"{row['status']}: {row['name']} — {row['detail']}" for row in checks]
    lines += ["", "Not exercised in this run:"]
    lines += ["- " + name for name in missing + list(UNEXERCISED)]
    if error:
        lines += ["", "Failure:", error]
    lines += ["", "Application-only screenshots:"] + ["- " + name for name in screenshots]
    (folder / "editor_verification.txt").write_text("\n".join(lines) + "\n")
    return result


class Capture:
    def __init__(self, app, args):
        import dearpygui.dearpygui as dpg
        self.dpg, self.app, self.args = dpg, app, args
        self.session, self.checks, self.screenshots = app.session, [], []
        self.window = None

    def frames(self, count=6):
        for _ in range(count):
            self.app.frame()
            time.sleep(.012)

    def xdo(self, *args):
        return subprocess.run([self.args.xdotool, *map(str, args)], check=True,
                              capture_output=True, text=True, timeout=10).stdout.strip()

    def centre(self, tag, *, fraction=.5):
        assert self.dpg.does_item_exist(tag), f"Missing widget: {tag}"
        state = self.dpg.get_item_state(tag)
        # Native menu headings expose their cursor position, but no rectangle.
        if "rect_min" not in state and self.dpg.get_item_info(tag)["parent"] == "main_menu":
            pos = state["pos"]
            return round(pos[0] + 8), round(pos[1] + self.dpg.get_item_height("main_menu") / 2)
        if "rect_min" not in state and self.dpg.get_item_info(tag)["type"].endswith("::mvMenuItem"):
            parent = self.dpg.get_item_info(tag)["parent"]
            assert self.dpg.get_item_info(parent)["parent"] == "main_menu" and self.dpg.get_value(parent), "Menu is closed"
            heading, pos = self.dpg.get_item_state(parent)["pos"], state["pos"]
            return round(heading[0] + pos[0] + 8), round(self.dpg.get_item_height("main_menu") + pos[1] + self.app.font_size / 2)
        pos, size = self.dpg.get_item_rect_min(tag), self.dpg.get_item_rect_size(tag)
        assert min(size) > 0, f"Widget has no visible rectangle: {tag}: {pos}, {size}"
        return round(pos[0] + size[0] * fraction), round(pos[1] + size[1] / 2)

    def move(self, point):
        # --sync can wait forever when the pointer is already at this position.
        self.xdo("mousemove", "--window", self.window, *map(round, point))
        self.frames()

    def click(self, tag=None, *, point=None, button=1):
        self.move(self.centre(tag) if point is None else point)
        self.xdo("mousedown", button); self.frames()
        self.xdo("mouseup", button); self.frames()

    def hotkey(self, key, *modifiers):
        for modifier in modifiers:
            self.xdo("keydown", modifier); self.frames()
        self.xdo("keydown", key); self.frames()
        self.xdo("keyup", key); self.frames()
        for modifier in reversed(modifiers):
            self.xdo("keyup", modifier); self.frames()

    def type_text(self, tag, text):
        self.click(tag, point=None)
        self.hotkey("a", "ctrl")
        if not str(text):
            self.hotkey("BackSpace")
        # Separate repeated character events with rendered frames. Sending an
        # entire string between frames can lose repeated keys in native DPG.
        for char in str(text):
            self.xdo("type", "--clearmodifiers", "--delay", "30", "--", char)
            self.frames(2)
        self.frames()
        if isinstance(self.dpg.get_value(tag), str):
            assert self.dpg.get_value(tag) == str(text), f"Native text delivery failed for {tag}"

    def drag(self, start, end, *, button=1):
        self.move(start)
        self.xdo("mousedown", button); self.frames()
        for index in range(1, 9):
            point = tuple(a + (b - a) * index / 8 for a, b in zip(start, end))
            self.move(point)
        self.frames()
        self.xdo("mouseup", button); self.frames()

    def world_point(self, x, y):
        camera = self.session.viewport.camera
        local = camera.world_to_screen(x, y)
        origin, size = self.dpg.get_item_rect_min("vp_image"), self.dpg.get_item_rect_size("vp_image")
        return (origin[0] + local[0] * size[0] / camera.width,
                origin[1] + local[1] * size[1] / camera.height)

    def state(self):
        from simworld.editor.state import world_fingerprint, store_order
        return world_fingerprint(self.session.world), store_order(self.session.world)

    def check(self, name, condition, detail):
        passed = bool(condition)
        self.checks.append({"name": name, "status": "PASS" if passed else "FAIL", "detail": str(detail)})
        print(f"{'PASS' if passed else 'FAIL'}: {name}: {detail}", flush=True)
        write_report(self.args.output, self.checks, screenshots=self.screenshots)
        if not passed:
            raise AssertionError(name + ": " + str(detail))

    def grab(self, name):
        path = self.args.output / (name + ".png")
        path.unlink(missing_ok=True)
        self.dpg.output_frame_buffer(str(path)); self.frames(3)
        assert path.is_file(), f"Screenshot not written: {path}"
        self.screenshots.append(str(path.relative_to(self.args.output)))

    def run(self):
        from simworld.editor.hierarchy import display_name, parent_of
        dpg, session = self.dpg, self.session
        self.frames(20)
        self.window = self.xdo("search", "--onlyvisible", "--name", "^simworld editor capture").splitlines()[-1]
        self.xdo("windowfocus", "--sync", self.window); self.frames()
        self.check("startup", len(session.world.entities()) == 62 and min(self.app._tex_size) > 100,
                   f"62-entity demo, texture={self.app._tex_size}, private X display")
        self.grab("01-startup")
        entity, target = session.world.entities()[:2]
        position = session.world.get(entity, "Position")
        self.click("btn_tool_select")
        self.click(point=self.world_point(position.x, position.y))
        self.check("viewport click selection", session.selection == [entity], f"selection={session.selection}")
        initial = self.state()
        point = self.world_point(position.x, position.y)
        self.drag(point, (point[0] + 40, point[1] - 30))
        moved = self.state()
        self.check("entity drag", moved != initial and len(session.history) == 1,
                   f"one move command; position={session.world.get(entity, 'Position')}")
        self.hotkey("z", "ctrl")
        self.check("Ctrl+Z exact undo", self.state() == initial, "full fingerprint and component-store order restored")
        self.hotkey("y", "ctrl")
        self.check("Ctrl+Y exact redo", self.state() == moved, "full fingerprint and store order reproduce drag")
        self.hotkey("z", "ctrl")
        self.move(self.world_point(45, 30))
        old_zoom = session.viewport.camera.zoom
        self.click(point=self.world_point(45, 30), button=4)
        self.check("wheel zoom", session.viewport.camera.zoom > old_zoom,
                   f"zoom {old_zoom:g} -> {session.viewport.camera.zoom:g}")
        camera = session.viewport.camera
        old_centre = camera.cx, camera.cy
        point = self.world_point(45, 30)
        self.drag(point, (point[0] + 40, point[1] + 25), button=2)
        self.check("middle drag pan", (camera.cx, camera.cy) != old_centre, f"camera=({camera.cx:g}, {camera.cy:g})")
        self.hotkey("f")
        expected_zoom = min(camera.width / session.world.width, camera.height / session.world.height) * .95
        self.check("F frames world", (camera.cx, camera.cy) == (48, 32) and abs(camera.zoom - expected_zoom) < 1e-9,
                   f"camera=(48,32), zoom={camera.zoom:g}")
        self.click("terrain_1")
        self.check("terrain palette selection", session.tool == "paint" and session.active_layer == "terrain"
                   and session.brush.value == 1, "water selected through the palette")
        before_paint, history_count = self.state(), len(session.history)
        self.drag(self.world_point(35, 25), self.world_point(43, 29))
        self.check("paint stroke", self.state() != before_paint, "real held stroke changed terrain cells")
        self.check("paint is one history step", len(session.history) == history_count + 1,
                   f"history {history_count} -> {len(session.history)}")
        self.hotkey("z", "ctrl")
        self.check("paint exact undo", self.state() == before_paint, "one Ctrl+Z restores all cells, fingerprint and store order")
        self.grab("02-painted-and-undone")
        self.click("tab_world")
        self.check("World tab", dpg.is_item_visible("world_summary"), "World panel summary visible after real tab click")
        self.click("tab_insp")
        self.check("Inspector tab and widgets", dpg.is_item_visible("insp_heading") and len(self.app.inspector.widgets) >= 15,
                   f"{len(self.app.inspector.widgets)} reflected field widgets constructed")
        self.move(self.world_point(45, 30)); self.hotkey("q"); self.hotkey("F2")
        self.check("F2 rename dialog", dpg.does_item_exist("rename_dialog"), "native F2 opened rename modal")
        rename_before = self.state()
        self.type_text("rename_value", "captured forager"); self.click("rename_apply")
        self.check("rename text and apply", display_name(session.world, entity) == "captured forager",
                   "typed text and clicked Apply")
        self.move(self.world_point(45, 30)); self.hotkey("z", "ctrl")
        self.check("rename exact undo", self.state() == rename_before, "name indexes, fingerprint and store order restored")
        source_tag, target_tag = self.app._hier_items[entity], self.app._hier_items[target]
        reparent_before = self.state()
        self.drag(self.centre(source_tag, fraction=.2), self.centre(target_tag, fraction=.2))
        self.check("hierarchy drag reparent", parent_of(session.world, entity) == target,
                   f"entity {entity} dropped on entity {target}")
        self.move(self.world_point(45, 30)); self.hotkey("z", "ctrl")
        self.check("reparent exact undo", self.state() == reparent_before,
                   "full fingerprint and component-store order restored")
        self.grab("03-hierarchy-and-inspector")
        # A hierarchy drop may change selection; select the first row by real input.
        self.click(self.app._hier_items[entity])
        widget = self.app.inspector.widgets[("Position", "x")]
        edit_before = self.state()
        old_x = session.world.get(entity, "Position").x
        self.type_text(widget, str(old_x + 2)); self.hotkey("Return")
        self.check("inspector numeric typing", abs(session.world.get(entity, "Position").x - old_x - 2) < 1e-5,
                   "typed Position.x through its native input widget")
        self.move(self.world_point(45, 30)); self.click(point=self.world_point(45, 30)); self.hotkey("z", "ctrl")
        self.check("inspector exact undo", self.state() == edit_before,
                   "Ctrl+Z restores typed edit with exact fingerprint and store order")
        self.click(self.app._hier_items[entity])
        entities_before = session.world.entities()
        self.type_text("hier_filter", "forager"); self.hotkey("Delete")
        self.check("Delete stays inside a focused text input", session.world.entities() == entities_before,
                   "Delete while typing a hierarchy filter did not delete the selected entity")
        self.type_text("hier_filter", ""); self.click("menu_edit")
        self.check("Edit menu", dpg.get_value("menu_edit"), "Edit popup opened by real click")
        self.click("menu_define_component")
        self.check("schema dialog opens", dpg.does_item_exist("schema_dialog") and dpg.is_item_visible("schema_name"),
                   "Define component menu item opened schema modal")
        self.grab("04-schema-dialog"); self.click("schema_cancel")
        play_before = self.state()
        self.click("btn_play"); self.frames(35)
        self.check("Play advances ticks", session.mode == "play" and session.world.tick > 0,
                   f"native Play click advanced to tick {session.world.tick}")
        played_tick = session.world.tick
        self.click("btn_stop")
        self.check("Stop restores exact state", session.mode == "edit" and self.state() == play_before,
                   f"Stop after tick {played_tick} restored all world data, RNG and component-store order")
        self.grab("05-stopped")
        self.move(self.world_point(45, 30)); self.hotkey("o", "ctrl")
        self.type_text("prompt_value", str(self.args.output / "does-not-exist.scene.json"))
        self.check("Open dialog typing", "does-not-exist" in dpg.get_value("prompt_value"), "Ctrl+O and actual path typing")
        errors_before = session.log.error_count
        self.click("prompt_apply")
        if dpg.does_item_exist("confirm_dialog"):
            self.click("confirm_discard")
        self.frames()
        console_lines = [str(dpg.get_value(item)) for item in dpg.get_item_children("console_list", 1)
                         if dpg.is_item_visible(item)]
        self.check("failed Open reaches console", session.log.error_count > errors_before
                   and any("does-not-exist" in row.message for row in session.log.entries(min_level="error"))
                   and any("does-not-exist" in line for line in console_lines),
                   f"errors {errors_before}->{session.log.error_count}; visible console rows={console_lines[-3:]}")
        if dpg.does_item_exist("prompt_dialog"):
            self.click("prompt_cancel")
        self.grab("06-failed-open-console")
        self.check("final window remains responsive", dpg.is_dearpygui_running() and self.state() == play_before,
                   "window alive and failed Open did not mutate world state")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "out/editor-capture")
    parser.add_argument("--use-display", action="store_true", help="Use an already isolated DISPLAY instead of starting Xvfb")
    parser.add_argument("--xdotool", default="xdotool", help="xdotool executable (default: PATH)")
    parser.add_argument("--xvfb-run", default="xvfb-run", help="xvfb-run executable (default: PATH)")
    args = parser.parse_args(argv)
    args.output = args.output.resolve(); args.output.mkdir(parents=True, exist_ok=True)
    write_report(args.output, [], error=PENDING)
    if not args.use_display:
        if shutil.which(args.xvfb_run) is None:
            write_report(args.output, [], error="xvfb-run unavailable; install Xvfb/xauth or pass --use-display with an isolated DISPLAY")
            return 2
        command = [args.xvfb_run, "-a", "-s", "-screen 0 1600x900x24", sys.executable, str(Path(__file__).resolve()),
                   "--use-display", "--output", str(args.output), "--xdotool", args.xdotool]
        env = {**os.environ, "LIBGL_ALWAYS_SOFTWARE": "1"}
        try:
            code = subprocess.run(command, cwd=ROOT, env=env).returncode
        except OSError as exc:
            write_report(args.output, [], error=f"Could not launch isolated capture: {exc}")
            return 2
        report = json.loads((args.output / "editor_verification.json").read_text())
        if report["error"] == PENDING:
            write_report(args.output, [], error=f"Isolated capture exited {code} before recording results.")
            return code or 1
        if code and not report["error"]:
            write_report(args.output, report["checks"], error=f"Capture process exited {code} after recording checks.",
                         screenshots=report["screenshots"])
        return code or (0 if report["ok"] else 1)
    if not os.environ.get("DISPLAY") or shutil.which(args.xdotool) is None:
        write_report(args.output, [], error="Real capture requires DISPLAY and xdotool; no input was exercised")
        return 2
    sys.path.insert(0, str(ROOT))
    app, capture = None, None
    try:
        from simworld.editor import EditorSession
        from simworld.editor.scenes import RecentFiles
        from simworld.editor.gui_dpg import EditorApp, open_target
        session = EditorSession(recent=RecentFiles(args.output / "recent.json"))
        open_target(session, ROOT / "examples/projects/demo_project")
        app = EditorApp(session, width=1600, height=900, title="simworld editor capture")
        app.setup()
        capture = Capture(app, args)
        capture.run()
        result = write_report(args.output, capture.checks, screenshots=capture.screenshots)
        print(f"Generated {args.output / 'editor_verification.txt'}: {result['passed']}/{len(CHECKS)} PASS", flush=True)
        return 0 if result["ok"] else 1
    except Exception:
        error = traceback.format_exc()
        if capture is not None and app is not None and app._ready:
            try:
                capture.grab("failure")
            except Exception:
                pass
        write_report(args.output, capture.checks if capture else [], error=error,
                     screenshots=capture.screenshots if capture else ())
        print(error, file=sys.stderr)
        return 1
    finally:
        if app is not None:
            app.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
