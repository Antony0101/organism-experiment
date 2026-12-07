"""Isolated real-X11 gate. Pointer/keyboard/WM close events enter through X11."""
from __future__ import annotations

import ctypes as c
import ctypes.util
from copy import deepcopy
import json
from math import hypot
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def check_display():
    display = os.environ.get("DISPLAY", "")
    try:
        if display.startswith(":"):
            connection = socket.socket(socket.AF_UNIX)
            connection.connect("/tmp/.X11-unix/X" + display[1:].split(".")[0])
        else:
            host, number = display.rsplit(":", 1)
            connection = socket.create_connection((host, 6000+int(number.split(".")[0])), timeout=2)
        connection.close()
    except (OSError, ValueError) as error:
        print(f"Native display unavailable: {error}")
        raise SystemExit(77)
    if not shutil.which("xdotool"):
        print("Native gate requires xdotool")
        raise SystemExit(77)


def wm_close(handle):
    """Send WM_DELETE_WINDOW; XDestroyWindow would bypass cancelable close."""
    class Data(c.Union):
        _fields_ = [("l", c.c_long*5), ("b", c.c_char*20)]
    class Client(c.Structure):
        _fields_ = [("type", c.c_int), ("serial", c.c_ulong), ("send_event", c.c_int),
                    ("display", c.c_void_p), ("window", c.c_ulong), ("message_type", c.c_ulong),
                    ("format", c.c_int), ("data", Data)]
    class Event(c.Union):
        _fields_ = [("client", Client), ("pad", c.c_long*24)]
    x = c.CDLL(ctypes.util.find_library("X11"))
    x.XOpenDisplay.argtypes, x.XOpenDisplay.restype = [c.c_char_p], c.c_void_p
    x.XInternAtom.argtypes, x.XInternAtom.restype = [c.c_void_p, c.c_char_p, c.c_int], c.c_ulong
    x.XSendEvent.argtypes = [c.c_void_p, c.c_ulong, c.c_int, c.c_long, c.POINTER(Event)]
    x.XFlush.argtypes = x.XCloseDisplay.argtypes = [c.c_void_p]
    display = x.XOpenDisplay(None)
    assert display
    try:
        event = Event()
        event.client.type, event.client.send_event = 33, 1
        event.client.display, event.client.window = display, handle
        event.client.message_type = x.XInternAtom(display, b"WM_PROTOCOLS", 0)
        event.client.format = 32
        event.client.data.l[0] = x.XInternAtom(display, b"WM_DELETE_WINDOW", 0)
        assert x.XSendEvent(display, handle, 0, 0, c.byref(event))
        x.XFlush(display)
    finally:
        x.XCloseDisplay(display)


def main():
    check_display()
    os.environ["QT_QPA_PLATFORM"] = "xcb"
    import PySide6
    from PySide6.QtCore import QPoint, QSettings, QTimer, Qt
    from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton
    from PySide6.QtTest import QTest
    from simworld import World, Position, Appearance, Brain
    from simworld.editor import EditorSession, world_fingerprint, store_order
    from simworld.editor.gui_qt import DesktopApp, ROLES

    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    report = {"result": "FAIL", "checks": {}, "input": "xdotool X11 pointer/keyboard and WM_DELETE_WINDOW ClientMessage",
              "Qt": PySide6.__version__, "physical_dual_monitor": "NOT RUN", "mixed_dpi": "NOT RUN",
              "Wayland_Windows_macOS": "NOT RUN"}
    world = World(12, 10, seed=7)
    world.define_terrain("land", 0, color=(50, 80, 60))
    world.define_terrain("water", 4, color=(40, 90, 180))
    world.fill_terrain("land")
    world.define_layer("heat", default=0, min=0, max=10)
    (output / "gate_probe.py").write_text('''from simworld import system
from simworld.brains import Policy, brain
@system(order=4)
def gate_probe(world):
    pass
@brain("native_counter")
class NativeCounter(Policy):
    def __init__(self, increment=1):
        super().__init__(increment=increment)
        self.increment = increment
        self.count = 0
    def decide(self, world, entity):
        self.count += self.increment
        return None
''')
    world.load_plugins(output)
    app = DesktopApp(EditorSession(world), settings=QSettings(str(output / "settings.ini"), QSettings.Format.IniFormat))
    entity = app.call(app.session.create_entity, [Appearance((240, 160, 40), 3)], name="Native marker", position=(3.5, 3.5))
    app.main.show()
    for role in ROLES[1:]:
        app.open_window(role)
    app.timer.start()

    def tool(*args):
        result = subprocess.run(["xdotool", *map(str, args)], capture_output=True, text=True, timeout=5)
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    def settle():
        QTest.qWait(90)

    def focus(window):
        tool("windowraise", int(window.winId()))
        tool("windowfocus", int(window.winId()))
        settle()
        tool("windowraise", int(window.winId()))
        settle()

    def click(widget):
        focus(widget.window())
        if not widget.isVisible():
            raise AssertionError(f"Hidden input {widget.objectName()}")
        point = widget.mapToGlobal(widget.rect().center())
        tool("mousemove", point.x(), point.y())
        settle()
        under = QApplication.widgetAt(point)
        report["last_click"] = {"target": type(widget).__name__, "under": type(under).__name__ if under else None,
                                "under_window": under.window().windowTitle() if under else None,
                                "point": [point.x(), point.y()], "x11": tool("getmouselocation", "--shell")}
        tool("mousedown", 1)
        QTest.qWait(35)
        tool("mouseup", 1)
        settle()

    def text(row, value, enter=True, form=None):
        focus(row.input.window())
        if form:
            # Instance rows now also include constraints, reset and reference
            # controls. Reveal the actual input rather than the taller row's
            # lower edge, which may lie beyond a compact scroll viewport.
            form.ensureWidgetVisible(row.input)
            settle()
            # Source ownership rows and deferred form layout can move a target
            # after the initial reveal. Scroll the actual viewport until its
            # input is hit-testable, before sending any editing keystrokes.
            for _ in range(25):
                point = row.input.mapToGlobal(row.input.rect().center())
                under = QApplication.widgetAt(point)
                visible = form.viewport().rect().contains(form.viewport().mapFromGlobal(point))
                if visible and (under is row.input or (under is not None and row.input.isAncestorOf(under))):
                    break
                local = form.viewport().mapFromGlobal(point)
                centre = form.viewport().mapToGlobal(form.viewport().rect().center())
                tool('mousemove', centre.x(), centre.y())
                tool('click', '--repeat', 2, '--delay', 15, 4 if local.y() < 0 else 5)
                settle()
            else:
                raise AssertionError(f'Native scroll could not reveal {row.input.objectName()}: '
                                     f'viewport={form.viewport().geometry()} point={point} under={type(under).__name__}')
        click(row.input)
        assert row.input.hasFocus(), f"Native click did not reach input {row.input.objectName()}: {report.get('last_click')}"
        tool("key", "ctrl+a")
        tool("type", "--clearmodifiers", "--delay", 8, "--", value)
        if enter:
            tool("key", "Return")
        settle()

    def toolbar(name):
        bar = app.main.findChildren(__import__('PySide6.QtWidgets', fromlist=['QToolBar']).QToolBar)[0]
        widget = bar.widgetForAction(app.actions[name])
        report["last_toolbar"] = {"name": name, "enabled": widget.isEnabled(), "point": [widget.mapToGlobal(widget.rect().center()).x(), widget.mapToGlobal(widget.rect().center()).y()]}
        click(widget)

    def click_item(tree, item):
        focus(tree.window())
        tree.scrollToItem(item)
        settle()
        point = tree.viewport().mapToGlobal(tree.visualItemRect(item).center())
        tool("mousemove", point.x(), point.y())
        tool("mousedown", 1)
        QTest.qWait(35)
        tool("mouseup", 1)
        settle()

    def cancel_modal():
        modal = QApplication.activeModalWidget()
        assert isinstance(modal, QMessageBox), "Expected application decision dialog"
        click(modal.button(QMessageBox.StandardButton.Cancel))

    def recovery_workflow(callback):
        """Run physical input inside exec(), reporting callback errors reliably."""
        errors = []

        def fail(error):
            errors.append(error)
            modal = QApplication.activeModalWidget()
            if modal is not None:
                modal.reject()
            dialog = getattr(app, "recovery_dialog", None)
            if dialog is not None:
                dialog.reject()

        def guarded(function):
            def run():
                try:
                    function()
                except Exception:
                    fail(traceback.format_exc())
            return run

        # A Python exception in a Qt timer callback otherwise only reaches
        # stderr and can leave the nested modal loop running indefinitely.
        watchdog = QTimer()
        watchdog.setSingleShot(True)
        watchdog.timeout.connect(lambda: fail("Native recovery workflow timed out."))
        watchdog.start(15000)
        QTimer.singleShot(200, guarded(lambda: callback(app.recovery_dialog, guarded)))
        try:
            assert app.show_recovery()
        finally:
            watchdog.stop()
        assert not errors, "\n".join(errors)

    def recovery_row(dialog, scene_name):
        for index in range(dialog.tree.topLevelItemCount()):
            row = dialog.tree.topLevelItem(index)
            entry = row.data(0, Qt.ItemDataRole.UserRole)
            if entry.scene_name == scene_name:
                click_item(dialog.tree, row)
                assert dialog.tree.currentItem() is row
                return entry
        raise AssertionError("Missing recovery row: " + scene_name)

    def exercise():
        nonlocal world
        try:
            assert app.qt.platformName() == "xcb"
            report["platform"] = app.qt.platformName()
            report["screens"] = [{"geometry": [s.geometry().x(), s.geometry().y(), s.geometry().width(), s.geometry().height()],
                                   "DPR": s.devicePixelRatio()} for s in app.qt.screens()]
            handles = {role: int(window.winId()) for role, window in app.windows.items()}
            assert len(set(handles.values())) == 5 and len(app.session._listeners) == 1
            for role, handle in handles.items():
                assert role in tool("getwindowname", handle)
            report["handles"] = handles
            others = {role: window.pos() for role, window in app.windows.items() if role != "Entities"}
            tool("windowmove", handles["Entities"], 350, 80)
            settle()
            assert app.windows["Entities"].pos().x() == 350
            assert all(app.windows[role].pos() == position for role, position in others.items())
            report["checks"]["five_native_handles_independent_move_one_session"] = "PASS"

            entities = app.windows["Entities"]
            focus(app.main)
            app.session.viewport.camera.fit(12, 10)
            app.viewport.update()
            settle()
            sx, sy = app.session.viewport.camera.world_to_screen(3.5, 3.5)
            origin = app.viewport.mapToGlobal(QPoint(round(sx), round(sy)))
            tool("mousemove", origin.x(), origin.y())
            tool("click", 1)
            settle()
            assert app.session.primary == entity
            assert str(entity) in entities.identity.text()
            report["checks"]["physical_viewport_shared_full_id_selection"] = "PASS"

            before = world_fingerprint(world), store_order(world)
            row = entities.form.rows[f"entity.{entity}.Position.x"]
            text(row, "6.5", form=entities.form)
            assert world.get(entity, Position).x == 6.5
            systems = app.windows["Systems"]
            click(systems.tree.viewport())
            tool("key", "ctrl+z")
            settle()
            assert (world_fingerprint(world), store_order(world)) == before
            report["checks"]["physical_instance_edit_cross_window_undo"] = "PASS"

            count, token = len(world.entities()), app.session.history.token
            text(row, "9", enter=False, form=entities.form)
            tool("key", "ctrl+d", "Delete", "ctrl+z")
            settle()
            assert len(world.entities()) == count and app.session.history.token == token
            typed = row.input.text()
            focus(systems)
            focus(entities)
            assert row.input.text() == typed
            row.discard()
            report["checks"]["physical_text_focus_guards_and_window_switch"] = "PASS"

            focus(app.main)
            tool("mousemove", origin.x(), origin.y())
            tool("mousedown", 1)
            settle()
            tool("mousemove", 1750, 950)
            settle()
            tool("mouseup", 1)
            settle()
            assert not app.session._pointer_active and app.viewport._gesture is None
            app.call(app.session.undo)
            assert (world_fingerprint(world), store_order(world)) == before
            tool("mousemove", origin.x(), origin.y())
            tool("mousedown", 1)
            settle()
            tool("key", "Escape")
            tool("mouseup", 1)
            settle()
            assert not app.session._pointer_active and app.viewport._gesture is None
            report["checks"]["physical_capture_outside_release_escape_exact_undo"] = "PASS"

            components = app.windows["Components"]
            click(components.new_schema)
            dialog = components.draft
            click(dialog.name)
            tool("type", "NativeAcceptance")
            click(next(button for button in dialog.findChildren(QPushButton) if button.text() == "Add field"))
            click(next(button for button in dialog.findChildren(QPushButton) if button.text() == "Apply"))
            assert dialog.review_plan is not None and "NativeAcceptance" not in app.session.schemas.schemas
            click(dialog.apply_button)
            assert "NativeAcceptance" in app.session.schemas.schemas
            report["checks"]["physical_user_type_draft_apply"] = "PASS"
            for i in range(components.catalog.topLevelItemCount()):
                item = components.catalog.topLevelItem(i)
                if item.text(0) == "NativeAcceptance":
                    click_item(components.catalog, item)
                    break
            click(components.edit_schema_button)
            dialog = components.draft
            focus(dialog)
            point = dialog.fields.viewport().mapToGlobal(dialog.fields.visualItemRect(dialog.fields.item(0, 2)).center())
            tool("mousemove", point.x(), point.y())
            tool("click", 1)
            settle()
            tool("key", "F2", "ctrl+a")
            tool("type", "9")
            settle()
            token = app.session.history.token
            assert dialog.pending and dialog.read_schema().fields[0].default == 9
            QTimer.singleShot(150, cancel_modal)
            wm_close(int(dialog.winId()))
            settle()
            assert dialog.isVisible() and dialog.pending and app.session.history.token == token
            assert app.session.schemas.schemas["NativeAcceptance"].fields[0].default == 0
            click(next(button for button in dialog.findChildren(QPushButton) if button.text() == "Cancel"))
            assert not dialog.isVisible()
            report["checks"]["physical_uncommitted_schema_cell_close_cancel"] = "PASS"

            for i in range(systems.tree.topLevelItemCount()):
                item = systems.tree.topLevelItem(i)
                if item.text(1) == "gate_probe":
                    click_item(systems.tree, item)
                    break
            text(systems.form.rows["system.gate_probe.order"], "-2", form=systems.form)
            assert world._systems["gate_probe"].order == -2
            world_window = app.windows["World"]
            text(world_window.form.rows["setting.default_speed"], "3", form=world_window.form)
            assert world.settings.default_speed == 3
            report["checks"]["physical_system_world_forms"] = "PASS"

            wm_close(handles["World"])
            settle()
            assert not world_window.isVisible()
            assert app.open_window("World") is world_window
            assert len(app.session._listeners) == 1
            report["checks"]["wm_auxiliary_close_reopen_same_document"] = "PASS"

            click(world_window.terrains)
            tool("key", "End", "Return")
            settle()
            assert app.session.brush.value == 4 and world_window.brush_value.text() == "4"
            click(world_window.apply_brush)
            assert app.session.active_layer == "terrain" and app.session.brush.value == 4
            paint_before = world_fingerprint(world), store_order(world)
            focus(app.main)
            tool("mousemove", origin.x(), origin.y())
            tool("mousedown", 1)
            settle()
            tool("mouseup", 1)
            settle()
            assert world.layers["terrain"].data[3, 3] == 4
            tool("key", "ctrl+z")
            settle()
            assert (world_fingerprint(world), store_order(world)) == paint_before
            tool("key", "q")
            report["checks"]["physical_terrain_palette_brush_paint_undo"] = "PASS"

            authored = world_fingerprint(world), store_order(world)
            toolbar("play")
            settle()
            assert world.tick > 0, (app.session.mode, app.timer.isActive(), app.last_error,
                                    [entry.format() for entry in app.session.log.entries()[-5:]],
                                    [item.key if hasattr(item, 'key') else 'schema' for item in app.pending_drafts()])
            snapshot = app.session._snapshot
            QTimer.singleShot(150, cancel_modal)
            wm_close(handles["Simulation"])
            settle()
            assert app.main.isVisible() and app.session.mode == "play" and app.session._snapshot is snapshot
            toolbar("pause")
            tick = world.tick
            for role in ROLES[1:]:
                app.open_window(role)
            settle()
            assert world.tick == tick
            toolbar("step")
            assert world.tick == tick+1
            toolbar("stop")
            assert app.session.mode == "edit" and (world_fingerprint(world), store_order(world)) == authored
            report["checks"]["physical_modes_one_timer_restore_and_wm_close_cancel"] = "PASS"
            # Actual native close buttons on each editor must resolve local drafts
            # before hiding. Main close already exercises the global path above.
            components = app.windows['Components']
            for role in ROLES[1:]:
                window = app.open_window(role)
                if role == 'Entities':
                    draft = window.form.rows[f'entity.{entity}.Position.x']
                    text(draft, '8.75', enter=False, form=window.form)
                elif role == 'Systems':
                    draft = window.form.rows['system.gate_probe.order']
                    text(draft, '7', enter=False, form=window.form)
                elif role == 'World':
                    draft = window.form.rows['setting.default_speed']
                    text(draft, '4', enter=False, form=window.form)
                else:
                    click(components.edit_schema_button)
                    draft = components.draft
                    click(draft.doc)
                    tool('type', 'Pending local close')
                    settle()
                assert draft.pending
                QTimer.singleShot(150, cancel_modal)
                wm_close(int(window.winId()))
                settle()
                assert window.isVisible() and draft.pending
                draft.discard()
                if role == 'Components':
                    draft.reject()
            report['checks']['wm_each_editor_draft_cancel_before_hide'] = 'PASS'
            snapshot = (world_fingerprint(world), store_order(world), app.session.history.token,
                        app.session.scene_path, tuple(app.session.selection))
            def repeated_closes():
                decision = QApplication.activeModalWidget()
                assert isinstance(decision, QMessageBox)
                for window in app.windows.values():
                    wm_close(int(window.winId()))
                assert all(not app.document_action(op) for op in ('quit', 'new', 'open'))
                QTest.qWait(80)
                assert QApplication.activeModalWidget() is decision
                assert all(window.isVisible() for window in app.windows.values())
                cancel_modal()
            QTimer.singleShot(180, repeated_closes)
            wm_close(handles['Simulation'])
            settle()
            assert snapshot == (world_fingerprint(world), store_order(world), app.session.history.token,
                                app.session.scene_path, tuple(app.session.selection))
            for window in list(app.windows.values())[1:]:
                wm_close(int(window.winId()))
                settle()
            assert app.main.isVisible() and not app._closed and app.timer.isActive()
            for role in ROLES[1:]:
                app.open_window(role)
            report['checks']['wm_repeated_closes_one_decision_final_editor_lifetime'] = 'PASS'
            blocked = output / "blocked"
            blocked.write_text("regular file blocks a directory")
            dirty = app.session.dirty
            assert not app.document_action("save", blocked / "failed.scene.json")
            assert app.session.dirty == dirty and app.main.isVisible()
            path = output / "native.scene.json"
            assert app.document_action("save", path)
            assert not app.session.dirty
            old_world = world
            assert app.document_action("open", path)
            world = app.session.world
            assert world is not old_world and world._systems["gate_probe"].order == -2
            assert world.settings.default_speed == 3 and "NativeAcceptance" in app.session.schemas.schemas
            report["checks"]["failed_save_preserves_dirty_and_scene_reopen_system_overrides"] = "PASS"
            click_item(entities.tree, entities.tree.topLevelItem(0))
            assert app.session.primary == entity
            for i in range(components.catalog.topLevelItemCount()):
                item = components.catalog.topLevelItem(i)
                if item.text(0) == "NativeAcceptance":
                    click_item(components.catalog, item)
                    break
            for role, window in app.windows.items():
                assert window.grab().save(str(output / (role.lower()+".png")))

            # Cache behavior must change through actual inspector input. Adding
            # the component and warming its policy are fixture setup, while the
            # configuration changes and history operations enter through X11.
            focus(entities)
            handle = entities.workspace_splitter.handle(1)
            point = handle.mapToGlobal(handle.rect().center())
            tool('mousemove', point.x(), point.y())
            tool('mousedown', 1)
            tool('mousemove', point.x(), point.y() - 160)
            tool('mouseup', 1)
            settle()
            app.call(app.session.add_component, entity, Brain,
                     {"kind": "random_walk", "params": {"step": 0}})
            configuration = world.get(entity, Brain)
            original_policy = configuration.get_policy()
            assert hypot(original_policy.decide(world, entity).dx,
                         original_policy.decide(world, entity).dy) == 0
            params = entities.form.rows[f"entity.{entity}.Brain.params"]
            text(params, '{"step": 2}', form=entities.form)
            assert configuration.policy is None
            changed = configuration.get_policy().decide(world, entity)
            assert abs(hypot(changed.dx, changed.dy) - 2) < 1e-12
            assert configuration.policy is not original_policy
            click(systems.tree.viewport())
            tool("key", "ctrl+z")
            settle()
            undone = world.get(entity, Brain).get_policy().decide(world, entity)
            assert hypot(undone.dx, undone.dy) == 0
            tool("key", "ctrl+y")
            settle()
            redone = world.get(entity, Brain).get_policy().decide(world, entity)
            assert abs(hypot(redone.dx, redone.dy) - 2) < 1e-12
            report["checks"]["physical_brain_configuration_decision_undo_redo"] = "PASS"

            text(entities.form.rows[f"entity.{entity}.Brain.kind"], "native_counter", form=entities.form)
            text(entities.form.rows[f"entity.{entity}.Brain.params"], '{"increment": 2}', form=entities.form)
            world.get(entity, Brain).get_policy().count = 7
            authored = world_fingerprint(world), store_order(world)
            authored_rng = deepcopy(world.rng.bit_generator.state)
            for _ in range(3):
                toolbar("step")
                assert app.session.mode == "paused" and world.get(entity, Brain).get_policy().count == 9
                toolbar("stop")
                assert app.session.mode == "edit" and world.get(entity, Brain).get_policy().count == 7
                assert (world_fingerprint(world), store_order(world)) == authored
                assert world.rng.bit_generator.state == authored_rng
            report["checks"]["physical_repeated_step_stop_stateful_policy_rng_order"] = "PASS"

            # A blocked destination is fixture state; Ctrl+S must travel through
            # the shared document workflow and expose the failed save in the UI.
            original_path = app.session.scene_path
            app.session.scene_path = blocked / "physical-failed.scene.json"
            save_before = (world_fingerprint(world), store_order(world), app.session.history.token,
                           tuple(app.session.selection), app.session.dirty)
            focus(app.main)
            tool("key", "ctrl+s")
            settle()
            assert app.session.save_outcome["state"] == "failed" and app.session.dirty
            assert "Save failed" in app.status.text() and app.main.isVisible()
            assert save_before == (world_fingerprint(world), store_order(world), app.session.history.token,
                                   tuple(app.session.selection), app.session.dirty)
            app.session.scene_path = original_path
            report["checks"]["physical_failed_save_preserves_authored_scene"] = "PASS"

            # Create an interrupted writer in another process. Its old complete
            # head remains authoritative despite a newer half-written bundle.
            app.timer.stop()
            fixture_root = output / "interrupted-recovery"
            fixture_code = '''
import json, os, sys
from pathlib import Path
from simworld import World, Position, Appearance
from simworld.editor import EditorSession, world_fingerprint, store_order
from simworld.editor import recovery
root = Path(sys.argv[1])
store = recovery.RecoveryStore(root)
w = World(5, 4, seed=173)
w.define_layer("recovered_heat", default=2.)
w.layers["recovered_heat"].data[1, 2] = 7.
w.spawn(Position(1.5, 2.5), Appearance((20, 140, 220), 2), name="Recovered marker")
w.resources["version"] = 11
w.rng.random(7)
s = EditorSession(w)
s.scene_name = "Interrupted edit"
s.document_id = "a" * 32
old = recovery.capture_recovery(s)
store.write(old)
expected = {"world": w.to_dict(), "fingerprint": world_fingerprint(w), "order": store_order(w),
            "document_id": s.document_id, "bundle_id": old.manifest["bundle_id"]}
(root / "expected.json").write_text(json.dumps(expected), encoding="utf-8")
other = EditorSession(World(2, 2, seed=91))
other.scene_name = "Dismiss me"
other.document_id = "b" * 32
store.write(recovery.capture_recovery(other))
w.resources["version"] = 99
w.layers["recovered_heat"].data.fill(99.)
def interrupt(event, path):
    if event == "member.layers.npz":
        os._exit(73)
recovery.recovery_checkpoint = interrupt
store.write(recovery.capture_recovery(s))
raise RuntimeError("The interruption boundary was not reached")
'''
            writer = subprocess.run([sys.executable, "-c", fixture_code, str(fixture_root)],
                                    cwd=ROOT, capture_output=True, text=True, timeout=20)
            assert writer.returncode == 73, writer.stdout + writer.stderr
            from simworld.editor.recovery import RecoveryStore
            app.autosave.store = RecoveryStore(fixture_root)
            expected = json.loads((fixture_root / "expected.json").read_text())
            captured = app.autosave.store.current(expected["document_id"])
            assert captured.manifest["bundle_id"] == expected["bundle_id"]
            assert any((fixture_root / expected["document_id"] / "bundles").glob(".*.tmp"))
            preserved = (app.session.world, world_fingerprint(world), app.session.history.token,
                         app.session.document_id, tuple(app.session.selection))

            def keep_capture(dialog, guarded):
                entry = recovery_row(dialog, "Interrupted edit")
                assert entry.status == "valid" and "Runtime policy" in dialog.details.toPlainText()
                assert dialog.grab().save(str(output / "recovery-catalog.png"))
                click(dialog.keep_button)
            recovery_workflow(keep_capture)
            assert preserved == (app.session.world, world_fingerprint(world), app.session.history.token,
                                 app.session.document_id, tuple(app.session.selection))

            dismissed = app.autosave.store.current("b" * 32)
            def dismiss_capture(dialog, guarded):
                recovery_row(dialog, "Dismiss me")
                click(dialog.dismiss_button)
                assert all(dialog.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole).scene_name != "Dismiss me"
                           for i in range(dialog.tree.topLevelItemCount()))
                click(dialog.keep_button)
            recovery_workflow(dismiss_capture)
            assert app.autosave.store.current("b" * 32).members == dismissed.members
            assert preserved == (app.session.world, world_fingerprint(world), app.session.history.token,
                                 app.session.document_id, tuple(app.session.selection))

            def restore_capture(dialog, guarded):
                recovery_row(dialog, "Interrupted edit")
                attempts = [80]
                def discard_current():
                    decision = QApplication.activeModalWidget()
                    if not isinstance(decision, QMessageBox):
                        # Native focus/raise and pointer movement process events
                        # before mouse release opens the decision. Wait for that
                        # observable dialog rather than racing a fixed delay.
                        attempts[0] -= 1
                        assert attempts[0] > 0, "Expected shared replacement decision"
                        QTimer.singleShot(75, guarded(discard_current))
                        return
                    click(decision.button(QMessageBox.StandardButton.Discard))
                QTimer.singleShot(100, guarded(discard_current))
                click(dialog.restore_button)
                assert not dialog.isVisible(), dialog.message.text()
            recovery_workflow(restore_capture)
            world = app.session.world
            assert world is not preserved[0] and app.session.mode == "edit" and app.session.dirty
            assert world.to_dict() == expected["world"]
            assert world_fingerprint(world) == expected["fingerprint"] and store_order(world) == expected["order"]
            assert app.session.recovery_origin == (expected["document_id"], expected["bundle_id"])
            assert world.resources["version"] == 11 and world.layers["recovered_heat"].data[1, 2] == 7.
            assert all("Interrupted edit" in window.windowTitle() for window in app.windows.values())
            assert all(window.isVisible() for window in app.windows.values())
            report["interrupted_writer"] = {"exit_code": writer.returncode, "boundary": "member.layers.npz",
                                             "restored_version": world.resources["version"]}
            report["checks"]["physical_interrupted_recovery_keep_dismiss_restore_shared_identity"] = "PASS"
            assert app.main.grab().save(str(output / "recovery-restored.png"))
            report["result"] = "PASS"
        except Exception:
            report["error"] = traceback.format_exc()
        finally:
            for role, window in app.windows.items():
                window.grab().save(str(output / (role.lower()+".png")))
            tool("mouseup", 1)
            tool("mouseup", 2)
            (output / "result.json").write_text(json.dumps(report, indent=2)+"\n")
            print("SIMWORLD_DESKTOP_RESULT=" + json.dumps(report), flush=True)
            app.shutdown()
            app.qt.exit(0 if report["result"] == "PASS" else 1)

    QTimer.singleShot(250, exercise)
    return app.qt.exec()


if __name__ == "__main__":
    raise SystemExit(main())
