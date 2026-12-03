"""EV2-063 direct authoring acceptance using physical input on a real X11 host.

World definitions are fixtures. Every claimed editor action below enters through
xdotool; Qt supplies observable widget geometry, assertions and event-loop waits.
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
    from PySide6.QtCore import QPoint, QSettings, QTimer, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from simworld import Appearance, Position, World
    from simworld.editor import EditorSession, store_order, world_fingerprint
    from simworld.editor.commands_world import Brush
    from simworld.editor.gui_entity_creator import EntityCreatorDialog
    from simworld.editor.gui_qt import DesktopApp
    from simworld.editor.gui_terrain_generator import TerrainGeneratorDialog

    output = Path(sys.argv[1]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    report = {'result': 'FAIL', 'checks': {}, 'images': {}, 'Qt': PySide6.__version__,
              'scope': 'EV2-063 real gestures for EV2-054–062 direct authoring',
              'input': 'xdotool native X11 pointer, keyboard, focus and window resize; QTest waits only',
              'fixture_setup': 'Static terrain/layer/prefab/entity definitions; seeded live RNG advanced before opening editor',
              'physical_dual_monitor': 'NOT RUN', 'mixed_dpi': 'NOT RUN',
              'Wayland_Windows_macOS': 'NOT RUN', 'large_scene_latency': 'NOT CERTIFIED'}
    world = World(24, 14, seed=6303, cell_size=1)
    world.define_terrain('land', 0, color=(60, 105, 55), fertility=1)
    world.define_terrain('water', 4, color=(40, 95, 180), passable=False)
    world.fill_terrain('land')
    world.define_layer('heat', dtype='float32', default=0, min=0, max=20)
    world.define_layer('sentinel', dtype='uint64', default=0)
    world.layers['sentinel'].data[:] = np.arange(24 * 14, dtype=np.uint64).reshape(14, 24) + np.uint64(2**63 + 21)
    first = world.spawn(Position(4.25, 4.5), Appearance((235, 160, 35), 2), name='First')
    second = world.spawn(Position(7.75, 5.25), Appearance((225, 190, 75), 2), name='Second')
    third = world.spawn(Position(18.5, 10.5), Appearance((150, 190, 230), 2), name='Outside box')
    hole = world.spawn()
    world.despawn(hole)
    world.define_prefab('native_marker', {'Position': {}, 'Appearance': {'color': [240, 100, 70], 'size': 2}})
    world.rng.random(17)
    session = EditorSession(world)
    session.set_active_layer('heat')
    session.brush = Brush('circle', .75, 'set', 6.25)
    session.set_tool('select')
    app = DesktopApp(session, settings=QSettings(str(output / 'settings.ini'), QSettings.Format.IniFormat))
    app.main.resize(1280, 900)
    app.main.move(10, 10)
    app.main.show()
    systems = app.open_window('Systems')
    app.timer.start()

    def tool(*args):
        result = subprocess.run(['xdotool', *map(str, args)], capture_output=True, text=True, timeout=6)
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    def settle():
        QTest.qWait(85)

    def focus(window):
        tool('windowraise', int(window.winId()))
        tool('windowfocus', int(window.winId()))
        settle()

    def key(keys):
        tool('key', keys)
        settle()

    def click_point(point):
        tool('mousemove', point.x(), point.y())
        tool('mousedown', 1)
        QTest.qWait(25)
        tool('mouseup', 1)
        settle()

    def click(widget):
        focus(widget.window())
        assert widget.isVisible() and widget.isEnabled(), type(widget).__name__
        point = widget.mapToGlobal(widget.rect().center())
        under = QApplication.widgetAt(point)
        report['last_click'] = {'target': type(widget).__name__, 'under': type(under).__name__ if under else None,
                                'point': [point.x(), point.y()]}
        click_point(point)

    def text(widget, value):
        click(widget)
        tool('key', 'ctrl+a')
        tool('type', '--clearmodifiers', '--delay', 2, '--', str(value))
        tool('key', 'Tab')
        settle()

    def combo(widget, index):
        click(widget)
        tool('key', 'Home')
        for _ in range(index):
            tool('key', 'Down')
        tool('key', 'Return')
        settle()
        assert widget.currentIndex() == index

    def move_world(x, y):
        sx, sy = session.viewport.camera.world_to_screen(x, y)
        point = app.viewport.mapToGlobal(QPoint(round(sx), round(sy)))
        tool('mousemove', point.x(), point.y())
        settle()
        return point

    def press():
        tool('mousedown', 1)
        settle()

    def release():
        tool('mouseup', 1)
        settle()

    def viewport_focus():
        focus(app.main)
        point = app.viewport.mapToGlobal(app.viewport.rect().center())
        tool('mousemove', point.x(), point.y())
        # A stationary middle click establishes canvas focus in every tool
        # without selecting, painting or placing an entity.
        tool('click', 2)
        settle()

    def select_tool(shortcut):
        viewport_focus()
        key(shortcut)
        # Tool panels can change canvas geometry. Fit only after it settles.
        key('f')
        settle()

    def save_image(name, widget=None):
        path = output / (name + '.png')
        assert (app.main if widget is None else widget).grab().save(str(path))
        report['images'][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()

    def data_state():
        return (world_fingerprint(world),
                tuple((name, layer.data.dtype.str, layer.data.shape, layer.data.tobytes())
                      for name, layer in world.layers.items()),
                deepcopy(world._alloc.to_dict()), store_order(world),
                deepcopy(world.rng.bit_generator.state))

    def history_state():
        return session.history.token, len(session.history)

    def exact_state():
        return (data_state(), history_state(), tuple(map(id, session.history._undo)),
                tuple(map(id, session.history._redo)), tuple(session.selection), session.dirty)

    def one_edit(before, before_history, label):
        assert not app.last_error, app.last_error
        assert len(session.history) == before_history[1] + 1
        assert session.history.undo_label == label, session.history.undo_label
        after = data_state()
        assert after != before
        viewport_focus()
        key('ctrl+z')
        assert data_state() == before, 'One Undo did not restore exact arrays, allocator, RNG, names and store order'
        assert history_state() == before_history
        key('ctrl+shift+z')
        assert data_state() == after, 'Redo did not reproduce the captured edit'
        key('ctrl+z')
        assert data_state() == before and history_state() == before_history

    def drag(start, end, gesture):
        move_world(*start)
        press()
        assert app.viewport._gesture == gesture, (app.viewport._gesture, app.last_error)
        move_world(*end)
        assert app.viewport._gesture == gesture, (app.viewport._gesture, app.last_error)

    def point_select(entity):
        select_tool('q')
        position = world.get(entity, Position)
        move_world(position.x, position.y)
        press()
        release()
        assert session.primary == entity

    def box_pair():
        select_tool('m')
        drag((2.5, 3), (9.5, 7), 'box')
        release()
        assert set(session.selection) == {first, second}, session.selection

    def edit_action(identity):
        focus(app.main)
        menu = app.main.edit_menu
        point = app.main.menuBar().mapToGlobal(app.main.menuBar().actionGeometry(menu.menuAction()).center())
        click_point(point)
        action = app.qt_actions[identity]
        assert action.isEnabled()
        click_point(menu.mapToGlobal(menu.actionGeometry(action).center()))

    def modal_workflow(identity, expected, handler):
        errors, handled = [], [False]
        timer, watchdog = QTimer(), QTimer()
        timer.setSingleShot(True)
        watchdog.setSingleShot(True)

        def abort(error):
            errors.append(error)
            timer.stop()
            modal = QApplication.activeModalWidget()
            if modal is not None:
                modal.reject()

        def advance():
            modal = QApplication.activeModalWidget()
            if not isinstance(modal, expected):
                timer.start(70)
                return
            handled[0] = True
            try:
                handler(modal)
            except Exception:
                abort(traceback.format_exc())

        timer.timeout.connect(advance)
        watchdog.timeout.connect(lambda: abort('Native authoring modal workflow timed out: ' + identity))
        timer.start(160)
        watchdog.start(25000)
        try:
            edit_action(identity)
            assert handled[0], 'Expected native dialog did not open: ' + identity
            assert not errors, '\n'.join(errors)
            assert QApplication.activeModalWidget() is None
        finally:
            timer.stop()
            watchdog.stop()

    def exercise():
        try:
            assert app.qt.platformName() == 'xcb'
            report['platform'] = app.qt.platformName()
            report['screens'] = [{'width': s.geometry().width(), 'height': s.geometry().height(),
                                  'DPR': s.devicePixelRatio()} for s in app.qt.screens()]
            focus(app.main)
            # Establish viewport keyboard focus using a neutral empty Select click.
            move_world(12, 12)
            press()
            release()

            select_tool('g')
            before, history = data_state(), history_state()
            drag((2.5, 2.5), (8.5, 6.5), 'shape')
            assert data_state() == before and history_state() == history
            release()
            assert app.viewport.region_bounds == (2, 2, 9, 7)
            assert data_state() == before and history_state() == history
            cells = set(app.viewport.preview_cells())
            save_image('region-selection')
            click(app.context_tools.fill_button)
            changed = {(int(x), int(y)) for y, x in np.argwhere(world.layers['heat'].data != 0)}
            assert changed == cells and all(world.layers['heat'].data[y, x] == 6.25 for x, y in cells), (
                sorted(changed), sorted(cells), np.unique(world.layers['heat'].data).tolist(), app.last_error)
            one_edit(before, history, 'Fill layer region')
            report['checks']['physical_region_selection_neutral_fill_one_exact_undo_redo'] = 'PASS'

            select_tool('g')
            canceled = exact_state()
            retained_bounds = app.viewport.region_bounds
            drag((3.5, 1.5), (14.5, 9.5), 'shape')
            key('Escape')
            release()
            assert app.viewport.region_bounds == retained_bounds and exact_state() == canceled
            report['checks']['physical_region_escape_preserves_prior_selection_world_history_and_redo'] = 'PASS'

            before = data_state(), history_state()
            point_select(third)
            assert before == (data_state(), history_state())
            box_pair()
            assert before == (data_state(), history_state())
            tool('keydown', 'Shift_L')
            drag((17, 9), (20, 12), 'box')
            release()
            tool('keyup', 'Shift_L')
            assert set(session.selection) == {first, second, third}
            assert before == (data_state(), history_state())
            save_image('box-additive-selection')
            report['checks']['physical_point_box_and_shift_additive_selection_are_state_neutral'] = 'PASS'

            box_pair()
            select_tool('q')
            before, history = data_state(), history_state()
            origins = {e: (world.get(e, Position).x, world.get(e, Position).y) for e in session.selection}
            drag(origins[first], (origins[first][0] + 3.2, origins[first][1] + 1.4), 'translate')
            predicted = app.viewport.moved_positions()
            assert len(predicted) == 2 and data_state() == before and history_state() == history
            save_image('group-translation-preview')
            release()
            assert tuple((e, world.get(e, Position).x, world.get(e, Position).y) for e, _, _ in predicted) == predicted
            deltas = [(x - origins[e][0], y - origins[e][1]) for e, x, y in predicted]
            assert np.allclose(deltas, deltas[0])
            one_edit(before, history, 'Move selected entities')
            report['checks']['physical_group_drag_detached_preview_shared_delta_one_exact_undo_redo'] = 'PASS'

            cancel_before = exact_state()
            drag(origins[first], (11, 8), 'translate')
            key('Escape')
            release()
            assert app.viewport._gesture is None and exact_state() == cancel_before
            report['checks']['physical_group_escape_preserves_world_rng_allocator_history_and_redo'] = 'PASS'

            drag(origins[first], (11, 8), 'translate')
            focus(systems)
            release()
            assert app.viewport._gesture is None and exact_state() == cancel_before
            report['checks']['physical_group_focus_change_cancels_without_partial_edit'] = 'PASS'

            focus(app.main)
            drag(origins[first], (11, 8), 'translate')
            tool('windowsize', int(app.main.winId()), 1320, 920)
            settle()
            release()
            assert app.viewport._gesture is None and exact_state() == cancel_before
            key('f')
            report['checks']['physical_group_window_resize_cancels_without_partial_edit'] = 'PASS'

            before, history = data_state(), history_state()
            move_world(*origins[first])
            press()
            outside = app.viewport.mapToGlobal(QPoint(app.viewport.width() + 50, app.viewport.height() // 2))
            tool('mousemove', outside.x(), outside.y())
            settle()
            assert app.viewport._gesture == 'translate' and data_state() == before
            expected = app.viewport.moved_positions()
            assert all(0 <= x < world.width and 0 <= y < world.height for _, x, y in expected)
            release()
            assert app.viewport._gesture is None
            assert tuple((e, world.get(e, Position).x, world.get(e, Position).y) for e, _, _ in expected) == expected
            one_edit(before, history, 'Move selected entities')
            report['checks']['physical_group_capture_release_outside_commits_one_bounded_exact_edit'] = 'PASS'

            before, history = data_state(), history_state()
            click(app.context_tools.snap)
            assert app.viewport.snap_enabled and data_state() == before and history_state() == history
            # Clicking the selected first entity retains the primary chosen by the box.
            move_world(*origins[first])
            press()
            move_world(8.9, 7.8)
            predicted = app.viewport.moved_positions()
            primary = next((x, y) for e, x, y in predicted if e == session.primary)
            assert primary == (np.floor(primary[0]) + .5, np.floor(primary[1]) + .5)
            assert data_state() == before
            release()
            assert all((world.get(e, Position).x, world.get(e, Position).y) == (x, y) for e, x, y in predicted)
            one_edit(before, history, 'Move selected entities')
            click(app.context_tools.snap)
            assert not app.viewport.snap_enabled and data_state() == before and history_state() == history
            report['checks']['physical_snap_on_off_primary_center_preserves_group_offsets'] = 'PASS'

            before, history = data_state(), history_state()

            def cancel_creator(dialog):
                combo(dialog.preset, 2)
                text(dialog.name, 'Canceled native entity')
                assert data_state() == before and history_state() == history
                click(dialog.cancel_button)

            modal_workflow('create_entity', EntityCreatorDialog, cancel_creator)
            assert data_state() == before and history_state() == history

            def create_marker(dialog):
                assert dialog.preset.currentData() == 'marker'
                text(dialog.name, 'Created native marker')
                text(dialog.x, 11.25)
                text(dialog.y, 9.75)
                assert data_state() == before and history_state() == history
                save_image('entity-creator-marker', dialog)
                click(dialog.create_button)

            modal_workflow('create_entity', EntityCreatorDialog, create_marker)
            entity = world.entity('Created native marker')
            assert (world.get(entity, Position).x, world.get(entity, Position).y) == (11.25, 9.75)
            assert world.has(entity, Appearance)
            one_edit(before, history, 'Create entity')
            report['checks']['physical_guided_marker_creator_cancel_and_confirm_exact_allocator_undo'] = 'PASS'

            before, history = data_state(), history_state()

            def create_advanced(dialog):
                combo(dialog.preset, 2)
                assert dialog.selected_components() == ['Position']
                # Native list keyboard toggles Appearance without calling setCheckState.
                click(dialog.components)
                key('Home')
                names = [dialog.components.item(i).text() for i in range(dialog.components.count())]
                for _ in range(names.index('Appearance')):
                    key('Down')
                key('space')
                assert set(dialog.selected_components()) == {'Position', 'Appearance'}
                text(dialog.name, 'Advanced native marker')
                text(dialog.x, 14.125)
                text(dialog.y, 2.25)
                assert data_state() == before
                save_image('entity-creator-advanced', dialog)
                click(dialog.create_button)

            modal_workflow('create_entity', EntityCreatorDialog, create_advanced)
            entity = world.entity('Advanced native marker')
            assert world.has(entity, Appearance)
            one_edit(before, history, 'Create entity')
            report['checks']['physical_advanced_component_choice_creates_one_valid_undoable_entity'] = 'PASS'

            select_tool('p')
            combo(app.context_tools.prefabs, 0)
            key('f')
            before, history = data_state(), history_state()
            move_world(11.2, 9.8)
            ghost = app.viewport.placement_preview()
            assert ghost is not None and ghost.prefab == 'native_marker'
            assert data_state() == before and history_state() == history
            save_image('prefab-single-ghost')
            press()
            release()
            placed = session.primary
            assert (world.get(placed, Position).x, world.get(placed, Position).y) == ghost.position
            one_edit(before, history, 'Place prefab batch')
            report['checks']['physical_prefab_hover_ghost_neutral_and_click_matches_one_exact_edit'] = 'PASS'

            before, history = data_state(), history_state()
            text(app.context_tools.count, 3)
            text(app.context_tools.spacing_x, 1.25)
            text(app.context_tools.spacing_y, .5)
            click(app.context_tools.snap)
            assert app.viewport.snap_enabled
            # A control has focus; click a neutral label then use the viewport's existing tool.
            focus(app.main)
            move_world(10.2, 8.8)
            ghosts = app.viewport.placement_previews()
            assert len(ghosts) == 3 and ghosts[0].position == (10.5, 8.5)
            assert tuple(g.position for g in ghosts) == ((10.5, 8.5), (11.75, 9), (13, 9.5))
            assert data_state() == before and history_state() == history
            save_image('prefab-batch-ghost')
            press()
            release()
            assert len(session.selection) == 3
            assert tuple((world.get(e, Position).x, world.get(e, Position).y) for e in session.selection) == tuple(g.position for g in ghosts)
            one_edit(before, history, 'Place prefab batch')
            report['checks']['physical_prefab_count_spacing_snapped_batch_one_exact_allocator_rng_undo_redo'] = 'PASS'

            before = exact_state()
            move_world(23.2, 13.2)
            assert 'inside' in app.context_tools.message.text().casefold()
            press()
            release()
            assert exact_state() == before
            assert app.last_error and 'inside' in app.last_error.casefold()
            report['checks']['physical_rejected_prefab_batch_allocates_nothing_and_preserves_redo'] = 'PASS'

            # Return to Select with keyboard focus established outside the text controls.
            select_tool('q')
            point_select(first)
            unrelated = world.layers['sentinel'].data.tobytes()
            entity_before = tuple((name, tuple(store.items())) for name, store in world._stores.items())
            for recipe_index, recipe_name in ((0, 'noise'), (1, 'blobs')):
                before, history = data_state(), history_state()
                desired = {}

                def generation(dialog):
                    combo(dialog.recipe, recipe_index)
                    text(dialog.seed, 6317)
                    combo(dialog.base, dialog.base.findText('land'))
                    combo(dialog.feature, dialog.feature.findText('water'))
                    if recipe_name == 'noise':
                        text(dialog.scale, 4.5)
                        text(dialog.octaves, 3)
                    else:
                        text(dialog.count, 9)
                        text(dialog.radius_min, 1.25)
                        text(dialog.radius_max, 3.25)
                    assert not dialog.apply_button.isEnabled()
                    click(dialog.preview_button)
                    assert dialog.candidate is not None, dialog.message.text()
                    initial = dialog.candidate.data.tobytes()
                    assert data_state() == before and history_state() == history
                    click(dialog.preview_button)
                    assert dialog.candidate.data.tobytes() == initial
                    assert data_state() == before and history_state() == history
                    text(dialog.seed, 6318)
                    assert dialog.candidate is None and not dialog.apply_button.isEnabled()
                    click(dialog.preview_button)
                    assert dialog.candidate is not None and dialog.apply_button.isEnabled(), dialog.message.text()
                    assert dialog.candidate.data.tobytes() != initial
                    desired['data'] = dialog.candidate.data.tobytes()
                    desired['dtype'] = dialog.candidate.data.dtype.str
                    assert data_state() == before and history_state() == history
                    save_image('generation-' + recipe_name, dialog)
                    click(dialog.apply_button)

                modal_workflow('generate_terrain', TerrainGeneratorDialog, generation)
                assert world.layers['terrain'].data.tobytes() == desired['data']
                assert world.layers['terrain'].data.dtype.str == desired['dtype']
                assert world.layers['sentinel'].data.tobytes() == unrelated
                assert tuple((name, tuple(store.items())) for name, store in world._stores.items()) == entity_before
                assert deepcopy(world.rng.bit_generator.state) == before[4]
                one_edit(before, history, 'Apply generated terrain')
                report['checks']['physical_' + recipe_name + '_repeat_seed_preview_neutral_controls_invalidate_apply_exact_undo_redo'] = 'PASS'

            before = exact_state()

            def cancel_generation(dialog):
                text(dialog.seed, 6319)
                click(dialog.preview_button)
                assert dialog.candidate is not None and data_state() == before[0]
                click(dialog.close_button)

            modal_workflow('generate_terrain', TerrainGeneratorDialog, cancel_generation)
            assert exact_state() == before
            report['checks']['physical_generation_close_discards_candidate_without_history_or_rng_change'] = 'PASS'
            save_image('authoring-phase-final')
            report['final_data_sha256'] = hashlib.sha256(repr(data_state()).encode()).hexdigest()
            report['unrelated_uint64_sha256'] = hashlib.sha256(unrelated).hexdigest()
            report['result'] = 'PASS'
        except Exception:
            report['error'] = traceback.format_exc()
        finally:
            tool('mouseup', 1)
            tool('keyup', 'Shift_L')
            save_image('final-window')
            (output / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
            print('SIMWORLD_AUTHORING_PHASE_RESULT=' + json.dumps(report), flush=True)
            app.shutdown()
            app.qt.exit(0 if report['result'] == 'PASS' else 1)

    QTimer.singleShot(300, exercise)
    return app.qt.exec()


if __name__ == '__main__':
    raise SystemExit(main())
