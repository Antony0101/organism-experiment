"""Supplemental EV2-049–053 authoring probe using physical X11 gestures.

This intentionally does not claim the broader EV2-063 authoring acceptance
gate: box selection, group movement and region/prefab workflows come later.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import traceback

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop_native_runner import check_display


def main():
    check_display()
    os.environ['QT_QPA_PLATFORM'] = 'xcb'
    import PySide6
    from PySide6.QtCore import QPoint, QSettings, QTimer
    from PySide6.QtGui import QImage
    from PySide6.QtTest import QTest
    from simworld import World, Position, Appearance
    from simworld.editor import EditorSession, world_fingerprint, store_order
    from simworld.editor.commands_world import Brush
    from simworld.editor.gui_qt import DesktopApp

    output = Path(sys.argv[1]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    report = {'result': 'FAIL', 'checks': {}, 'images': {}, 'Qt': PySide6.__version__,
              'scope': 'Supplemental EV2-049–053; EV2-063 acceptance gate not claimed',
              'input': 'xdotool native X11 keyboard, pointer, focus and window resize; QTest waits only',
              'physical_dual_monitor': 'NOT RUN', 'mixed_dpi': 'NOT RUN', 'other_operating_systems': 'NOT RUN'}
    world = World(24, 14, seed=179)
    world.define_layer('heat', dtype='float32', default=0, min=0, max=20)
    world.layers['heat'].data[2, 2] = 7.25
    world.spawn(Position(18.5, 11.5), Appearance((240, 170, 30), 2), name='Unchanged marker')
    world.rng.random(11)
    session = EditorSession(world)
    session.set_active_layer('heat')
    session.brush = Brush('circle', 1.4, 'set', 3)
    app = DesktopApp(session, settings=QSettings(str(output / 'settings.ini'), QSettings.Format.IniFormat))
    app.main.show()
    systems = app.open_window('Systems')
    app.timer.start()

    def tool(*args):
        result = subprocess.run(['xdotool', *map(str, args)], capture_output=True, text=True, timeout=5)
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    def settle():
        QTest.qWait(110)

    def focus(window):
        tool('windowraise', int(window.winId()))
        tool('windowfocus', int(window.winId()))
        settle()

    def move_widget(widget):
        point = widget.mapToGlobal(widget.rect().center())
        tool('mousemove', point.x(), point.y())
        settle()

    def move_world(x, y):
        sx, sy = session.viewport.camera.world_to_screen(x, y)
        point = app.viewport.mapToGlobal(QPoint(round(sx), round(sy)))
        tool('mousemove', point.x(), point.y())
        settle()
        return point

    def key(value):
        tool('key', value)
        settle()

    def press():
        tool('mousedown', 1)
        settle()

    def release():
        tool('mouseup', 1)
        settle()

    def model():
        return (world_fingerprint(world), tuple((name, layer.data.dtype.str, layer.data.shape, layer.data.tobytes())
                                               for name, layer in world.layers.items()),
                deepcopy(world.rng.bit_generator.state), store_order(world), session.history.token,
                len(session.history), tuple(session.selection), session.dirty)

    def complete_state():
        return model(), tuple(map(id, session.history._undo)), tuple(map(id, session.history._redo))

    def save_image(name):
        path = output / (name + '.png')
        assert app.main.grab().save(str(path))
        report['images'][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()

    def pixels():
        image = app.viewport.grab().toImage().convertToFormat(QImage.Format.Format_RGBA8888)
        return (image.width(), image.height(), np.frombuffer(image.constBits(), dtype=np.uint8).copy())

    def begin_shape(shortcut, start, end):
        key(shortcut)
        move_world(*start)
        press()
        assert app.viewport._gesture == 'shape', app.last_error
        move_world(*end)  # One native motion: the implementation must fill the gap.
        assert app.viewport._gesture == 'shape', app.last_error
        cells = app.viewport.preview_cells()
        assert cells and len(cells) == len(set(cells))
        return cells

    def commit_and_undo(before, original, cells, label):
        release()
        assert not app.last_error, app.last_error
        assert app.viewport._gesture is None and not session._pointer_active
        assert len(session.history) == before[5] + 1
        assert session.history.undo_label == label
        changed = {(int(x), int(y)) for y, x in np.argwhere(world.layers['heat'].data != original)}
        assert changed == set(cells), (len(changed), len(cells))
        assert all(world.layers['heat'].data[y, x] == 7.25 for x, y in cells)
        assert world.rng.bit_generator.state == before[2]
        assert store_order(world) == before[3]
        committed = world.layers['heat'].data.tobytes()
        key('ctrl+z')
        assert model() == before, 'One Undo did not restore exact data, RNG, order and history point'
        key('ctrl+shift+z')
        assert world.layers['heat'].data.tobytes() == committed
        assert len(session.history) == before[5] + 1
        key('ctrl+z')
        assert model() == before

    def exercise():
        try:
            assert app.qt.platformName() == 'xcb'
            report['platform'] = app.qt.platformName()
            report['screens'] = [{'width': s.geometry().width(), 'height': s.geometry().height(),
                                  'DPR': s.devicePixelRatio()} for s in app.qt.screens()]
            focus(app.main)
            # Focus the viewport with a neutral Select click before using keys.
            move_widget(app.viewport)
            press()
            release()
            key('f')
            before = complete_state()
            key('b')
            move_world(11.5, 7.5)
            cells = app.viewport.preview_cells()
            assert cells and app.context_tools.paint_controls.isVisible()
            assert 'heat' in app.context_tools.message.text() and 'bounds' in app.context_tools.message.text()
            ghost = pixels()
            save_image('brush-footprint')
            assert complete_state() == before
            move_widget(app.context_tools.tool)
            assert not app.viewport.preview_cells()
            plain = pixels()
            assert ghost[:2] == plain[:2] and not np.array_equal(ghost[2], plain[2])
            assert complete_state() == before
            report['checks']['physical_brush_hover_visible_ghost_state_rng_history_neutral'] = 'PASS'

            move_world(2.5, 2.5)
            key('i')
            assert app.current_tool == 'eyedropper'
            press()
            release()
            assert app.current_tool == 'paint' and session.brush.value == 7.25
            assert 'heat cell (2, 2)' in app.context_tools.message.text()
            assert app.context_tools.value.text() == '7.25'
            assert complete_state() == before
            save_image('sampled-value')
            report['checks']['physical_eyedropper_reads_value_without_layer_history_or_rng_change'] = 'PASS'

            original = world.layers['heat'].data.copy()
            before_model = model()
            cells = begin_shape('r', (3.5, 3.5), (9.5, 8.5))
            assert set(cells) == {(x, y) for y in range(3, 9) for x in range(3, 10)}
            assert model() == before_model
            save_image('rectangle-preview')
            commit_and_undo(before_model, original, cells, 'Paint rectangle')
            report['checks']['physical_rectangle_preview_one_entry_exact_undo_redo'] = 'PASS'

            before_cancel = complete_state()
            begin_shape('r', (5.5, 2.5), (16.5, 9.5))
            assert complete_state() == before_cancel
            key('Escape')
            release()
            assert app.viewport._gesture is None
            assert complete_state() == before_cancel
            report['checks']['physical_rectangle_escape_preserves_data_rng_history_and_redo'] = 'PASS'

            before_model = model()
            cells = begin_shape('l', (1.5, 10.5), (22.5, 3.5))
            assert (1, 10) in cells and (22, 3) in cells
            assert set(range(1, 23)).issubset({x for x, y in cells})
            # The thick brush raster must be connected despite one long motion.
            remaining = set(cells)
            reachable = {remaining.pop()}
            frontier = list(reachable)
            while frontier:
                x, y = frontier.pop()
                for neighbor in ((x-1, y), (x+1, y), (x, y-1), (x, y+1)):
                    if neighbor in remaining:
                        remaining.remove(neighbor)
                        reachable.add(neighbor)
                        frontier.append(neighbor)
            assert not remaining, 'Fast line drag left a disconnected footprint'
            assert model() == before_model
            save_image('line-preview')
            commit_and_undo(before_model, original, cells, 'Paint line')
            report['checks']['physical_long_line_connected_preview_one_entry_exact_undo_redo'] = 'PASS'

            before_cancel = complete_state()
            begin_shape('r', (4.5, 3.5), (12.5, 8.5))
            focus(systems)
            release()
            assert app.viewport._gesture is None
            assert complete_state() == before_cancel
            report['checks']['physical_focus_change_cancels_shape_without_history_entry'] = 'PASS'

            focus(app.main)
            begin_shape('l', (2.5, 11.5), (20.5, 4.5))
            tool('windowsize', int(app.main.winId()), 1080, 850)
            settle()
            release()
            assert app.viewport._gesture is None and not app.viewport.preview_cells()
            assert complete_state() == before_cancel
            save_image('authoring-final')
            report['checks']['physical_window_resize_cancels_shape_without_data_or_history_change'] = 'PASS'
            report['baseline_layer_sha256'] = hashlib.sha256(original.tobytes()).hexdigest()
            report['final_layer_sha256'] = hashlib.sha256(world.layers['heat'].data.tobytes()).hexdigest()
            report['result'] = 'PASS'
        except Exception:
            report['error'] = traceback.format_exc()
        finally:
            tool('mouseup', 1)
            save_image('final-window')
            (output / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
            print('SIMWORLD_AUTHORING_RESULT=' + json.dumps(report), flush=True)
            app.shutdown()
            app.qt.exit(0 if report['result'] == 'PASS' else 1)

    QTimer.singleShot(250, exercise)
    return app.qt.exec()


if __name__ == '__main__':
    raise SystemExit(main())
