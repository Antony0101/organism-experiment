"""EV2-093 bounded native scale and accessibility exposure probe.

Run on the existing authenticated X11 helper in a private dbus-run-session.
All claimed pointer/keyboard/move/resize actions use xdotool. Qt accessibility
queries and the explicit placement recovery API are labeled separately.
"""
from __future__ import annotations

import argparse
import ast
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from time import monotonic
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop_native_runner import check_display

SOURCE_FILES = ("tests/accessibility_native_runner.py", "tests/test_accessibility_native.py",
                "simworld/editor/gui_qt.py", "simworld/editor/gui_keyboard.py",
                "simworld/editor/gui_layout.py", "simworld/editor/gui_appearance.py")
HELPER_FILES = ("run-native-x11", "run-x11.py", "README.txt", "packages.txt", "Xvfb-relocation.txt")


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scale", type=float, choices=(1., 1.5), required=True)
    args = parser.parse_args()
    check_display()
    if os.environ.get("QT_QPA_PLATFORM", "xcb") != "xcb":
        raise SystemExit("This probe requires native xcb, not offscreen/minimal")
    os.environ["QT_QPA_PLATFORM"] = "xcb"
    import PySide6
    from PySide6.QtCore import QPoint, QSettings, Qt, QTimer, qVersion
    from PySide6.QtGui import QAccessible
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QScrollArea
    from simworld import Appearance, Position, World
    from simworld.editor import EditorSession, store_order, world_fingerprint
    from simworld.editor.gui_layout import reveal_in_scroll_areas
    from simworld.editor.gui_qt import DesktopApp

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if (output / "result.json").exists():
        raise SystemExit("Use a fresh evidence directory; an existing report is never overwritten")
    report = {"schema_version": 1, "result": "FAIL", "checks": {}, "images": {},
              "input": "xdotool X11 pointer, keyboard, native window move and resize",
              "requested_scale": args.scale, "Qt": qVersion(), "PySide6": PySide6.__version__,
              "physical_dual_monitor": "NOT RUN", "physical_mixed_dpi": "NOT RUN",
              "Wayland": "NOT RUN", "Windows": "NOT RUN", "macOS": "NOT RUN",
              "Orca_screen_reader_acceptance": "NOT RUN",
              "limits": ["One authenticated virtual X11 screen; 1.5 is emulated uniform scale, not mixed monitor hardware.",
                         "Accessible object exposure is not screen-reader usability or accessibility certification.",
                         "Placement recovery uses the existing editor API after an actual external offscreen move.",
                         "No file dialogs, plugin execution, simulation stepping or inherited authoring workflows are replayed."],
              "source_sha256": {name: digest(ROOT / name) for name in SOURCE_FILES},
              "native_helper_sha256": {name: digest(Path('/tmp/simworld-native-tools') / name)
                                       for name in HELPER_FILES if (Path('/tmp/simworld-native-tools') / name).is_file()},
              "qt_environment": {name: os.environ.get(name) for name in (
                  'QT_QPA_PLATFORM', 'QT_SCALE_FACTOR', 'QT_FONT_DPI', 'QT_AUTO_SCREEN_SCALE_FACTOR',
                  'QT_LINUX_ACCESSIBILITY_ALWAYS_ON')}, "native_points": []}
    qt = QApplication.instance() or QApplication([])
    qt.setApplicationName("Simworld EV2-093 native probe")
    qt.setQuitOnLastWindowClosed(False)
    world = World(12, 10, seed=93)
    world.define_terrain("land", 0, color=(45, 70, 50))
    world.fill_terrain("land")
    entity = world.spawn(Position(2, 3), Appearance((230, 160, 40), 2), name="Scale probe")
    session = EditorSession(world)
    session.select(entity)
    app = None

    def state():
        return (world_fingerprint(world), store_order(world), deepcopy(world.rng.bit_generator.state),
                session.history.token, session.history.revision,
                tuple(map(id, session.history._undo)), tuple(map(id, session.history._redo)),
                session.dirty, session.document_id, tuple(session.selection), world.tick, session.mode)

    def command(arguments, *, deadline=15):
        """Pump the actual Qt application while an out-of-process client runs."""
        child = subprocess.Popen(list(map(str, arguments)), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        stop = monotonic() + deadline
        try:
            while child.poll() is None:
                if monotonic() >= stop:
                    raise TimeoutError("External client deadline exceeded: " + str(arguments[0]))
                QTest.qWait(5)
            stdout, stderr = child.communicate()
            if child.returncode:
                raise AssertionError(f"{arguments[0]} failed ({child.returncode}): {stderr.strip()}")
            qt.processEvents()
            return stdout.strip()
        finally:
            if child.poll() is None:
                child.kill()
            child.communicate()

    def tool(*arguments):
        return command(["xdotool", *arguments])

    def wait(predicate, message, seconds=5):
        stop = monotonic() + seconds
        while not predicate():
            if monotonic() >= stop:
                raise AssertionError(message)
            QTest.qWait(10)
        qt.processEvents()

    def external_geometry(window):
        values = dict(line.split("=", 1) for line in tool("getwindowgeometry", "--shell", int(window.winId())).splitlines())
        return {name: int(value) for name, value in values.items()}

    def capture(name, widget):
        pixmap = widget.grab()
        path = output / (name + ".png")
        assert pixmap.save(str(path))
        report["images"][path.name] = {"sha256": digest(path), "physical_size": [pixmap.width(), pixmap.height()],
                                     "device_pixel_ratio": pixmap.devicePixelRatio()}

    try:
        app = DesktopApp(session, settings=QSettings(str(output / "desktop.ini"), QSettings.Format.IniFormat),
                         recovery_root=output / "recovery")
        app.main.show()
        entities = app.open_window("Entities")
        assert qt.platformName() == "xcb" and len(qt.screens()) == 1
        screen = qt.primaryScreen()
        dpr, available = screen.devicePixelRatio(), screen.availableGeometry()
        assert abs(dpr - args.scale) < .01
        assert available.x() == available.y() == 0
        assert available.width() >= 1000 and available.height() >= 600
        report["platform"] = qt.platformName()
        report["screens"] = [{"name": s.name(), "geometry": s.geometry().getRect(),
                              "available_geometry": s.availableGeometry().getRect(),
                              "device_pixel_ratio": s.devicePixelRatio(), "logical_dpi": s.logicalDotsPerInch(),
                              "physical_dpi": s.physicalDotsPerInch()} for s in qt.screens()]
        report["scale_kind"] = "native fixture DPR 1" if args.scale == 1 else "emulated uniform DPR 1.5"
        app.main.setGeometry(20, 20, min(800, available.width() - 80), min(560, available.height() - 80))
        entities.setGeometry(70, 40, min(900, available.width() - 100), min(570, available.height() - 80))
        app.ensure_reachable(app.main)
        app.ensure_reachable(entities)
        QTest.qWait(100)
        assert not app.timer.isActive()
        before = state()
        advances = []
        original_advance = app.controller.advance
        def advance(seconds):
            advances.append(seconds)
            return original_advance(seconds)
        app.controller.advance = advance

        def focus_window(window):
            tool("windowraise", int(window.winId()), "windowfocus", int(window.winId()))
            wait(lambda: qt.activeWindow() is window, "Native focus did not activate the requested window")

        def click(widget, label):
            focus_window(widget.window())
            reveal_in_scroll_areas(widget)
            QTest.qWait(60)  # Settle font/layout/scroll range before converting coordinates.
            reveal_in_scroll_areas(widget)
            qt.processEvents()
            point = widget.mapToGlobal(widget.rect().center())
            under = QApplication.widgetAt(point)
            assert widget.isVisible() and widget.isEnabled()
            assert under is widget or (under is not None and widget.isAncestorOf(under)), (label, type(under).__name__)
            physical = QPoint(round(point.x() * dpr), round(point.y() * dpr))
            tool("mousemove", physical.x(), physical.y())
            location = dict(line.split("=", 1) for line in tool("getmouselocation", "--shell").splitlines())
            assert (int(location['X']), int(location['Y'])) == (physical.x(), physical.y())
            report["native_points"].append({"target": label, "logical": [point.x(), point.y()],
                                            "physical": [physical.x(), physical.y()], "dpr": dpr})
            tool("mousedown", 1)
            QTest.qWait(20)
            tool("mouseup", 1)
            QTest.qWait(40)

        width, height = min(820, available.width() - 100), min(540, available.height() - 100)
        tool("windowmove", int(entities.winId()), round(90 * dpr), round(50 * dpr))
        tool("windowsize", int(entities.winId()), round(width * dpr), round(height * dpr))
        wait(lambda: abs(entities.width() - width) <= 2 and abs(entities.height() - height) <= 2,
             "Qt logical size did not follow native physical resize")
        geometry = external_geometry(entities)
        assert abs(geometry["WIDTH"] - entities.width() * dpr) <= 2
        assert abs(geometry["HEIGHT"] - entities.height() * dpr) <= 2
        assert abs(entities.x() - 90) <= 2 and abs(entities.y() - 50) <= 2
        report["native_geometry"] = {"logical": entities.geometry().getRect(), "physical": geometry}
        report["checks"]["native_move_resize_logical_physical_mapping"] = "PASS"

        tool("windowmove", int(entities.winId()), round((available.width() + 150) * dpr),
             round((available.height() + 100) * dpr))
        wait(lambda: entities.x() > available.right(), "Native offscreen move was not observed by Qt")
        app.ensure_reachable(entities)
        QTest.qWait(60)
        assert available.contains(entities.frameGeometry())
        report["placement_recovery"] = {"method": "DesktopApp.ensure_reachable after actual xdotool offscreen move",
                                         "recovered_logical_frame": entities.frameGeometry().getRect(),
                                         "available_logical_geometry": available.getRect()}
        report["checks"]["offscreen_native_move_then_api_placement_recovery"] = "PASS"

        click(app.context_tools.tool, "Simulation tool selector")
        wait(lambda: qt.activePopupWidget() is not None, "Native combo click did not open its popup")
        tool("key", "--clearmodifiers", "Escape")
        wait(lambda: qt.activePopupWidget() is None, "Native Escape did not close the combo popup")
        assert qt.activeWindow() is app.main and app.context_tools.tool.hasFocus()
        assert session.tool == 'select' and session.mode == 'edit'
        row = entities.form.rows[f"entity.{entity}.Position.x"]
        original_text = row.input.text()
        click(row.input, "Position.x retained field")
        assert row.input.hasFocus() and qt.activeWindow() is entities
        tool("key", "--clearmodifiers", "ctrl+a", "type", "--clearmodifiers", "--delay", 4, "--", "7.625")
        wait(lambda: row.input.text() == "7.625" and row.pending, "Native typing did not retain the field draft")
        assert world.get(entity, 'Position').x == 2 and state() == before
        report["checks"]["native_independent_window_focus_and_form_draft"] = "PASS"
        capture("pending-field", entities)

        def accessible(widget):
            interface = QAccessible.queryAccessibleInterface(widget)
            assert interface is not None and interface.isValid()
            action = interface.actionInterface()
            actions = list(action.actionNames()) if action is not None else []
            flags = interface.state()
            return {"role": interface.role().name, "role_id": interface.role().value,
                    "name": interface.text(QAccessible.Text.Name),
                    "description": interface.text(QAccessible.Text.Description), "value": interface.text(QAccessible.Text.Value),
                    "rect": interface.rect().getRect(), "child_count": interface.childCount(),
                    "state": {name: bool(getattr(flags, name)) for name in (
                        'disabled', 'focusable', 'focused', 'editable', 'readOnly', 'selected', 'expanded', 'collapsed')},
                    "actions": actions, "action_key_bindings": {name: action.keyBindingsForAction(name) for name in actions}}

        report["qt_accessibility"] = {"active": QAccessible.isActive(), "query_only": True,
                                      "objects": {name: accessible(widget) for name, widget in (
                                          ('entities_window', entities), ('name_filter', entities.search),
                                          ('hierarchy', entities.tree), ('first_row', entities.first_row),
                                          ('position_x', row.input), ('field_apply', row.apply),
                                          ('field_discard', row.discard_button))}}
        objects = report["qt_accessibility"]["objects"]
        assert objects["name_filter"]["role"] == "EditableText" and objects["name_filter"]["name"]
        assert objects["hierarchy"]["role"] == "Tree" and objects["hierarchy"]["name"] == "Entity hierarchy"
        assert objects["position_x"]["name"] == "Position.x" and objects["position_x"]["state"]["focused"]
        assert objects["position_x"]["value"] == "7.625" and objects["position_x"]["state"]["editable"]
        assert objects["field_discard"]["role_id"] == QAccessible.Role.PushButton.value and objects["field_discard"]["actions"]
        report["checks"]["qt_accessible_roles_names_states_and_action_exposure"] = "PASS"

        def atspi_probe():
            missing = [name for name in ('gdbus', 'busctl') if not shutil.which(name)]
            if not Path('/usr/share/dbus-1/services/org.a11y.Bus.service').is_file():
                missing.append('org.a11y.Bus service')
            if missing or not os.environ.get('DBUS_SESSION_BUS_ADDRESS'):
                return {"status": "NOT RUN", "reason": "Private DBus/client tools unavailable", "missing": missing}
            address_reply = command(['gdbus', 'call', '--session', '--dest', 'org.a11y.Bus', '--object-path',
                                     '/org/a11y/bus', '--method', 'org.a11y.Bus.GetAddress'])
            address, = ast.literal_eval(address_reply)
            assert address.startswith('unix:path=' + os.environ['XDG_RUNTIME_DIR'] + '/')
            def rpc(bus, path, interface, method, *arguments, operation='call'):
                result = command(['busctl', '--address=' + address, '--json=short', operation,
                                  bus, path, interface, method, *arguments])
                data = json.loads(result)['data']
                return data if operation == 'get-property' else data[0]
            root = ('org.a11y.atspi.Registry', '/org/a11y/atspi/accessible/root')
            children = []
            stop = monotonic() + 8
            while not children and monotonic() < stop:
                children = rpc(*root, 'org.a11y.atspi.Accessible', 'GetChildren')
                if not children:
                    QTest.qWait(50)
            assert children, 'Qt did not register an application on the private AT-SPI bus'
            nodes, pending, seen, errors = [], [(child, 0) for child in children], set(), []
            report['atspi'] = {'status': 'INCOMPLETE', 'nodes': nodes, 'action_query_errors': errors}
            traversal_deadline = monotonic() + 25
            while pending and len(nodes) < 120:
                assert monotonic() < traversal_deadline, 'Private AT-SPI traversal exceeded 25 seconds'
                (bus, path), depth = pending.pop(0)
                if (bus, path) in seen or depth > 18:
                    continue
                seen.add((bus, path))
                name = rpc(bus, path, 'org.a11y.atspi.Accessible', 'Name', operation='get-property')
                role = rpc(bus, path, 'org.a11y.atspi.Accessible', 'GetRoleName')
                flags = rpc(bus, path, 'org.a11y.atspi.Accessible', 'GetState')
                interfaces = rpc(bus, path, 'org.a11y.atspi.Accessible', 'GetInterfaces')
                node = {"name": name, "role": role, "state_words": flags, "interfaces": interfaces, "depth": depth}
                if 'org.a11y.atspi.Action' in interfaces:
                    try:
                        node['actions'] = rpc(bus, path, 'org.a11y.atspi.Action', 'GetActions')
                    except AssertionError as error:
                        errors.append(str(error))
                nodes.append(node)
                unrelated_window = role == 'frame' and 'Entities' not in name
                if not unrelated_window and role not in ('menu bar', 'menu', 'tool bar', 'status bar', 'combo box', 'list'):
                    descendants = rpc(bus, path, 'org.a11y.atspi.Accessible', 'GetChildren')
                    # Keep this a bounded representative Entities exposure
                    # probe, without walking hidden tool options in Simulation.
                    pending.extend((child, depth + 1) for child in descendants)
                if any(n['name'] == 'Position.x' for n in nodes) and any(n.get('actions') for n in nodes):
                    break
            assert any(node['name'] == qt.applicationName() for node in nodes), 'Private AT-SPI application identity missing'
            assert any('Entities' in node['name'] for node in nodes), 'Private AT-SPI editor window missing'
            assert any(node['name'] == 'Position.x' for node in nodes), 'Private AT-SPI field name not reached within bound'
            assert any(node.get('actions') for node in nodes), 'Private AT-SPI action interface not exposed'
            return {"status": "PASS", "client": "out-of-process gdbus/busctl while Qt event loop is pumped",
                    "private_runtime_verified": True, "query_only": True, "max_nodes": 120, "max_depth": 18,
                    "nodes": nodes, "action_query_errors": errors,
                    "screen_reader_acceptance": "NOT RUN"}

        report["atspi"] = atspi_probe()
        report["checks"]["private_atspi_export_observation"] = report["atspi"]["status"]
        assert state() == before and row.input.hasFocus() and row.pending
        tool("key", "--clearmodifiers", "Escape")
        wait(lambda: not row.pending and row.input.text() == original_text, "Native Escape did not cancel the field draft")
        assert row.input.hasFocus() and state() == before
        report["checks"]["native_escape_cancel_keeps_world_and_focus"] = "PASS"
        capture('entities-cancelled-default-font', entities)
        # This is explicitly a presentation API probe, not claimed as a native
        # Preferences workflow. Retain the same focused field at the largest font.
        app.appearance.apply('high_contrast', 22)
        QTest.qWait(100)
        assert row.input.hasFocus() and state() == before
        font_points = {'input': row.input.font().pointSize(),
                       'field_label': row.label.font().pointSize(),
                       'styled_error': row.error.font().pointSize(),
                       'styled_header': entities.form.group_headers['Position'].font().pointSize()}
        assert all(points == 22 for points in font_points.values()), font_points
        focus_viewports = []
        ancestor = row.input.parentWidget()
        while ancestor is not None:
            if isinstance(ancestor, QScrollArea):
                viewport = ancestor.viewport()
                center = row.input.mapTo(viewport, row.input.rect().center())
                visible = viewport.rect().contains(center)
                focus_viewports.append({'scroll_area': ancestor.objectName() or type(ancestor).__name__,
                                        'center': [center.x(), center.y()],
                                        'viewport': [viewport.width(), viewport.height()],
                                        'center_visible': visible})
                assert visible, focus_viewports[-1]
            ancestor = ancestor.parentWidget()
        assert focus_viewports
        report['large_font_presentation_api'] = {
            'method': "AppearancePreferences.apply('high_contrast', 22)",
            'focus_retained': True, 'accessible_field': accessible(row.input),
            'font_points': row.input.font().pointSize(), 'widget_font_points': font_points,
            'focus_viewports': focus_viewports, 'world_unchanged': True}
        assert report['large_font_presentation_api']['font_points'] == 22
        timers = [timer for window in app.windows.values() for timer in window.findChildren(QTimer)]
        assert timers.count(app.timer) == 1 and all(not timer.isActive() for timer in timers)
        assert advances == [] and all(window.desktop.controller is app.controller for window in app.windows.values())
        report["invariants"] = {"fingerprint_order_rng_history_dirty_selection_unchanged": True,
                                 "world_tick": world.tick, "mode": session.mode,
                                 "shared_controllers": 1, "simulation_timers": 1, "active_app_qtimers": 0,
                                 "controller_advance_calls": 0, "constructed_roles": list(app.windows)}
        report["checks"]["state_rng_order_history_and_idle_timer_neutrality"] = "PASS"
        capture("entities-final", entities)
        capture("simulation-final", app.main)
        for name, recorded in report["source_sha256"].items():
            assert digest(ROOT / name) == recorded, 'Source changed while native evidence was captured: ' + name
        report["result"] = "PASS"
    except BaseException as error:
        report["error"] = f"{type(error).__name__}: {error}"
        traceback.print_exc()
        if app is not None:
            try:
                capture("failure", qt.activeWindow() or app.main)
            except Exception:
                pass
    finally:
        if app is not None:
            app.shutdown()
        report["check_count"] = len(report["checks"])
        report["image_count"] = len(report["images"])
        (output / "result.json").write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
        print(json.dumps({"result": report['result'], "scale": args.scale,
                          "checks": report['check_count'], "output": str(output),
                          "error": report.get('error')}, indent=2), flush=True)
    return 0 if report['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
