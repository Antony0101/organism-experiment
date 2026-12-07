"""Bounded project workflow with actual X11 input and unmodified Qt pickers.

Project-folder creation and moving/editing fixture files are setup, not claimed
as editor commands. All supported opening, world creation, saving, replacement
decisions, stepping and reloading below enter through physical input.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop_native_runner import check_display


def main():
    check_display()
    os.environ['QT_QPA_PLATFORM'] = 'xcb'
    import PySide6
    from PySide6.QtCore import QSettings, QTimer, Qt
    from PySide6.QtWidgets import QApplication, QFileDialog, QLineEdit, QMessageBox, QScrollArea
    from PySide6.QtTest import QTest
    from simworld import World, Position
    from simworld.editor import EditorSession, world_fingerprint, store_order
    from simworld.editor.project import ProjectManager
    from simworld.editor.gui_qt import DesktopApp, ROLES
    from simworld.editor.gui_workspace import NewWorldDialog
    from simworld.editor.gui_source_activation import SourceActivationDialog

    output = Path(sys.argv[1]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    source = output / 'original-project'
    moved = output / 'moved-project'
    project = ProjectManager.create(source, 'Native workspace')

    def plugin_text(value):
        return ('from simworld import system\n'
                '@system(order=40)\n'
                'def workspace_probe(world):\n'
                f'    world.resources["workspace_probe"] = {value}\n')

    (project.plugins_dir / 'workspace_probe.py').write_text(plugin_text(17))
    report = {'result': 'FAIL', 'checks': {}, 'input': 'xdotool X11 pointer and keyboard; actual unmodified QFileDialog',
              'Qt': PySide6.__version__, 'fixture_setup': ['ProjectManager.create(empty project folder)',
              'write trusted project plugin', 'rename project directory', 'edit moved plugin source'],
              'physical_dual_monitor': 'NOT RUN', 'mixed_dpi': 'NOT RUN', 'other_operating_systems': 'NOT RUN'}
    app = DesktopApp(EditorSession(World(4, 4)), settings=QSettings(str(output / 'settings.ini'), QSettings.Format.IniFormat))
    app.main.show()
    for role in ROLES[1:]:
        app.open_window(role)
    app.timer.start()

    def tool(*args):
        result = subprocess.run(['xdotool', *map(str, args)], capture_output=True, text=True, timeout=5)
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    def settle():
        QTest.qWait(100)

    def focus(window):
        tool('windowraise', int(window.winId()))
        tool('windowfocus', int(window.winId()))
        settle()

    def point_click(point):
        tool('mousemove', point.x(), point.y())
        tool('mousedown', 1)
        QTest.qWait(25)
        tool('mouseup', 1)
        settle()

    def click(widget):
        focus(widget.window())
        assert widget.isVisible() and widget.isEnabled(), type(widget).__name__
        # Native editor bodies can now overflow into retained scroll areas.
        # Scroll their actual bars rather than clicking clipped coordinates.
        areas = []
        parent = widget.parentWidget()
        while parent is not None:
            if isinstance(parent, QScrollArea):
                areas.append(parent)
            parent = parent.parentWidget()
        for area in reversed(areas):
            for _ in range(60):
                point = widget.mapTo(area.viewport(), widget.rect().center())
                bounds = area.viewport().rect().adjusted(2, 2, -2, -2)
                if bounds.contains(point):
                    break
                vertical = point.y() < bounds.top() or point.y() > bounds.bottom()
                bar = area.verticalScrollBar() if vertical else area.horizontalScrollBar()
                assert bar.isVisible() and bar.maximum() > bar.minimum(), ('Unreachable native target', widget.objectName())
                backwards = point.y() < bounds.top() if vertical else point.x() < bounds.left()
                tool('mousemove', bar.mapToGlobal(bar.rect().center()).x(), bar.mapToGlobal(bar.rect().center()).y())
                tool('click', '--repeat', 2, '--delay', 10, 4 if backwards else 5)
                settle()
            assert area.viewport().rect().contains(widget.mapTo(area.viewport(), widget.rect().center())), (
                'Native scrolling did not reveal target', widget.objectName())
        point = widget.mapToGlobal(widget.rect().center())
        under = QApplication.widgetAt(point)
        assert under is widget or (under is not None and widget.isAncestorOf(under)), (
            'Native target is clipped or covered', type(widget).__name__, widget.objectName(), type(under).__name__)
        point_click(point)

    def type_into(widget, value, *, enter=False):
        click(widget)
        tool('key', 'ctrl+a')
        tool('type', '--clearmodifiers', '--delay', 2, '--', str(value))
        if enter:
            tool('key', 'Return')
        settle()

    def shortcut(keys):
        focus(app.main)
        # A command shortcut must not also select/move a viewport entity.
        click(app.mode_hint)
        tool('key', keys)
        settle()

    def menu_action(identity):
        focus(app.main)
        menu = next(action.menu() for action in app.main.menuBar().actions() if action.text() == 'File')
        point_click(app.main.menuBar().mapToGlobal(app.main.menuBar().actionGeometry(menu.menuAction()).center()))
        action = app.qt_actions[identity]
        assert action.isEnabled()
        point_click(menu.mapToGlobal(menu.actionGeometry(action).center()))

    def modal_sequence(trigger, steps):
        """Poll observable dialogs; callback errors terminate nested exec loops."""
        errors, index = [], [0]
        timer = QTimer()
        timer.setSingleShot(True)
        watchdog = QTimer()
        watchdog.setSingleShot(True)

        def abort(message):
            errors.append(message)
            timer.stop()
            # Reject the actual active dialog, never programmatically accept.
            modal = QApplication.activeModalWidget()
            if modal is not None:
                modal.reject()

        def advance():
            if index[0] >= len(steps) or errors:
                return
            expected, handler = steps[index[0]]
            modal = QApplication.activeModalWidget()
            if not isinstance(modal, expected):
                timer.start(70)
                return
            report['last_modal'] = {'class': type(modal).__name__, 'title': modal.windowTitle(), 'step': index[0]}
            index[0] += 1
            # Click can enter another nested exec; arm the next observer first.
            if index[0] < len(steps):
                timer.start(150)
            try:
                handler(modal)
            except Exception:
                abort(traceback.format_exc())

        timer.timeout.connect(advance)
        watchdog.timeout.connect(lambda: abort('Native modal workflow timed out: ' + repr(report.get('last_modal'))))
        timer.start(180)
        watchdog.start(18000)
        try:
            trigger()
            for _ in range(200):
                if errors or index[0] == len(steps) and QApplication.activeModalWidget() is None:
                    break
                QTest.qWait(100)
            assert not errors, '\n'.join(errors)
            assert index[0] == len(steps), f'Missing picker/decision {index[0]} of {len(steps)}'
            assert QApplication.activeModalWidget() is None, 'Dialog did not close after physical input'
        finally:
            timer.stop()
            watchdog.stop()

    def choose_path(dialog, path):
        assert isinstance(dialog, QFileDialog)
        report.setdefault('pickers', []).append({'caption': dialog.windowTitle(), 'path': str(path),
                                                'mode': dialog.fileMode().name, 'filters': dialog.nameFilters()})
        assert dialog.grab().save(str(output / f'picker-{len(report["pickers"])}.png'))
        field = dialog.findChild(QLineEdit, 'fileNameEdit')
        assert field is not None, 'Real Qt file picker has no editable file-name control'
        type_into(field, path, enter=True)

    def identity(path, mode='edit'):
        expected_mode = {'edit': 'Edit', 'paused': 'Paused preview', 'play': 'Preview'}[mode]
        assert app.session.mode == mode
        assert app.session.scene_path == path
        assert len({int(window.winId()) for window in app.windows.values()}) == 5
        for role, window in app.windows.items():
            assert window.isVisible(), role
            assert app.session.title in window.windowTitle(), (role, window.windowTitle())
            assert expected_mode in window.windowTitle(), (role, window.windowTitle())
            assert app.session.scene_name in window.statusBar().currentMessage()
        report.setdefault('identity_states', []).append({'scene': str(path), 'project': str(app.session.project.root) if app.session.project else None,
                                                        'mode': mode, 'titles': {r: w.windowTitle() for r, w in app.windows.items()}})

    def toolbar(name):
        click(app.toolbar.widgetForAction(app.actions[name]))

    def exercise():
        try:
            assert app.qt.platformName() == 'xcb'
            report['platform'] = app.qt.platformName()
            report['screens'] = [{'width': s.geometry().width(), 'height': s.geometry().height(), 'DPR': s.devicePixelRatio()} for s in app.qt.screens()]
            modal_sequence(lambda: menu_action('open_project'), [(QFileDialog, lambda d: choose_path(d, source))])
            assert app.session.project.root == source
            assert app.session.world.plugin_names() == ['plugin:workspace_probe']
            report['checks']['physical_project_folder_picker'] = 'PASS'

            def create_world(dialog):
                type_into(dialog.width, 9)
                type_into(dialog.height, 7)
                type_into(dialog.seed, 123)
                click(dialog.template)
                tool('key', 'End', 'Return')
                settle()
                assert '9 × 7' in dialog.summary.text()
                click(dialog.create_button)

            modal_sequence(lambda: shortcut('ctrl+n'), [(NewWorldDialog, create_world)])
            assert (app.session.world.width, app.session.world.height, app.session.world.settings.seed) == (9, 7, 123)
            assert len(app.session.world.entities()) == 12
            assert app.session.project.root == source
            report['checks']['physical_world_wizard_preserves_project'] = 'PASS'

            scene = source / 'scenes' / 'workspace.scene.json'
            modal_sequence(lambda: shortcut('ctrl+shift+s'), [(QFileDialog, lambda d: choose_path(d, scene))])
            assert scene.is_file() and not app.session.dirty
            assert app.session.last_successful_save['path'] == scene
            identity(scene)
            envelope = json.loads(scene.read_text())
            saved_plugin = next(m for m in envelope['world']['modules'] if m['name'] == 'plugin:workspace_probe')
            assert 'file' not in saved_plugin['options']
            report['checks']['physical_save_as_picker_shared_five_window_identity'] = 'PASS'

            source.rename(moved)
            assert not source.exists()
            modal_sequence(lambda: menu_action('open_project'), [(QFileDialog, lambda d: choose_path(d, moved))])
            scene = moved / 'scenes' / 'workspace.scene.json'
            assert app.session.project.root == moved
            assert app.session.world.modules['plugin:workspace_probe'].options['file'] == str(moved / 'plugins' / 'workspace_probe.py')
            identity(scene)
            report['checks']['physical_moved_project_reopen_without_original_path'] = 'PASS'

            toolbar('step')
            assert app.session.world.resources['workspace_probe'] == 17
            identity(scene, 'paused')
            toolbar('stop')
            assert 'workspace_probe' not in app.session.world.resources
            identity(scene)
            report['checks']['physical_plugin_execution_and_shared_mode_restore'] = 'PASS'

            (moved / 'plugins' / 'workspace_probe.py').write_text(plugin_text(29))
            modal_sequence(lambda: click(app.windows['Systems'].reload_button),
                           [(SourceActivationDialog, lambda d: click(d.reload_button))])
            assert not app.last_error, app.last_error
            toolbar('step')
            assert app.session.world.resources['workspace_probe'] == 29
            toolbar('stop')
            identity(scene)
            report['checks']['physical_reload_executes_moved_plugin_source'] = 'PASS'

            entities = app.windows['Entities']
            item = entities.tree.topLevelItem(0)
            assert item is not None
            focus(entities)
            entities.tree.scrollToItem(item)
            point_click(entities.tree.viewport().mapToGlobal(entities.tree.visualItemRect(item).center()))
            entity = app.session.primary
            row = entities.form.rows[f'entity.{entity}.Position.x']
            entities.form.ensureWidgetVisible(row)
            settle()
            type_into(row.input, '8.125')
            assert row.pending
            draft_text = row.input.text()
            before = (app.session.world, world_fingerprint(app.session.world), store_order(app.session.world), app.session.history.token,
                      tuple(app.session.selection), app.session.document_id, app.session.scene_path, app.session.mode)

            def cancel_replacement(dialog):
                assert dialog.windowTitle() == 'Unsaved authored scene'
                click(dialog.button(QMessageBox.StandardButton.Cancel))

            modal_sequence(lambda: shortcut('ctrl+o'), [(QFileDialog, lambda d: choose_path(d, scene)), (QMessageBox, cancel_replacement)])
            after = (app.session.world, world_fingerprint(app.session.world), store_order(app.session.world), app.session.history.token,
                     tuple(app.session.selection), app.session.document_id, app.session.scene_path, app.session.mode)
            assert before == after
            assert row.pending and row.input.text() == draft_text
            identity(scene)
            report['checks']['physical_picker_replacement_cancel_preserves_raw_draft_and_document'] = 'PASS'
            row.discard()

            # A canceled picker itself also leaves the shared document intact.
            def cancel_picker(dialog):
                assert isinstance(dialog, QFileDialog)
                focus(dialog)
                tool('key', 'Escape')
                settle()

            modal_sequence(lambda: shortcut('ctrl+o'), [(QFileDialog, cancel_picker)])
            assert before == (app.session.world, world_fingerprint(app.session.world), store_order(app.session.world), app.session.history.token,
                              tuple(app.session.selection), app.session.document_id, app.session.scene_path, app.session.mode)
            report['checks']['physical_scene_picker_cancel_preserves_document'] = 'PASS'
            report['result'] = 'PASS'
        except Exception:
            report['error'] = traceback.format_exc()
        finally:
            for role, window in app.windows.items():
                window.grab().save(str(output / (role.lower() + '.png')))
            tool('mouseup', 1)
            (output / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
            print('SIMWORLD_WORKSPACE_RESULT=' + json.dumps(report), flush=True)
            app.shutdown()
            app.qt.exit(0 if report['result'] == 'PASS' else 1)

    QTimer.singleShot(250, exercise)
    return app.qt.exec()


if __name__ == '__main__':
    raise SystemExit(main())
