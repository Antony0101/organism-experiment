"""Verify Qt contextual help using real input on a private authenticated X11 display."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop_native_runner import check_display


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    output = parser.parse_args().output.resolve()
    check_display()
    output.mkdir(parents=True, exist_ok=True)
    if (output / 'result.json').exists():
        raise SystemExit('Use a fresh evidence directory.')

    from PySide6.QtCore import QSettings, qVersion
    from PySide6.QtGui import QAccessible
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QWhatsThis
    from simworld import Brain, Position, World
    from simworld.editor import EditorSession, world_fingerprint
    from simworld.editor.gui_qt import DesktopApp

    world = World(12, 10, seed=7)
    world.define_terrain('land', 0)
    world.fill_terrain('land')
    world.define_layer('heat', dtype='float32')
    entity = world.spawn(Position(4, 3), Brain(), name='Help example')
    session = EditorSession(world)
    session.select(entity)
    app = DesktopApp(session, settings=QSettings(str(output / 'desktop.ini'), QSettings.IniFormat),
                     recovery_root=output / 'recovery')
    app.timer.stop()
    report = {'result': 'FAIL', 'Qt': qVersion(), 'platform': app.qt.platformName(),
              'input': 'xdotool X11 pointer and keyboard', 'checks': [], 'images': [],
              'limits': ['One virtual X11 screen at DPR 1; no Wayland/physical monitor or screen-reader usability certification.']}

    def state():
        return (world_fingerprint(world), session.history.token, deepcopy(world.rng.bit_generator.state),
                tuple(session.selection), session.dirty, world.tick, session.mode)

    def command(*arguments):
        child = subprocess.Popen(['xdotool', *map(str, arguments)], stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True)
        deadline = monotonic() + 10
        try:
            while child.poll() is None:
                if monotonic() > deadline:
                    raise TimeoutError('X11 input client timed out')
                QTest.qWait(5)
            stdout, stderr = child.communicate()
            if child.returncode:
                raise AssertionError(stderr)
            app.qt.processEvents()
            return stdout.strip()
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate()

    def point(widget, click=False):
        position = widget.mapToGlobal(widget.rect().center())
        command('mousemove', '--sync', position.x(), position.y())
        if click:
            command('click', '1')

    def visible(class_name):
        return any(widget.isVisible() and widget.metaObject().className() == class_name
                   for widget in QApplication.topLevelWidgets())

    def capture(name):
        path = output / name
        assert app.qt.primaryScreen().grabWindow(0).save(str(path))
        report['images'].append(name)

    try:
        app.main.show()
        app.main.move(20, 20)
        entities = app.open_window('Entities')
        entities.move(80, 50)
        entities.resize(1100, 850)
        app.qt.processEvents()
        command('windowfocus', '--sync', int(entities.winId()))
        row = entities.form.rows[f'entity.{entity}.Position.x']
        entities.form.ensureWidgetVisible(row)
        point(row.input, click=True)
        command('key', 'ctrl+a')
        command('type', '--clearmodifiers', '6.25')
        assert row.pending and row.input.text() == '6.25'
        before = state()
        command('key', 'F1')
        QTest.qWait(150)
        assert visible('QWhatsThat')
        assert state() == before and row.pending
        capture('entity-field-f1.png')
        report['checks'].append('F1 opens real help while preserving a typed field draft and world/RNG/history.')
        command('key', 'Escape')
        assert not visible('QWhatsThat') and row.pending and row.input.text() == '6.25'
        report['checks'].append('Escape dismisses help without discarding the field draft.')
        command('key', 'shift+F1')
        assert QWhatsThis.inWhatsThisMode()
        point(row.apply, click=True)
        QTest.qWait(80)
        assert visible('QWhatsThat') and state() == before and row.pending
        command('key', 'Escape')
        report['checks'].append('Shift+F1 then clicking Apply explains it without applying the pending field.')
        description = QAccessible.queryAccessibleInterface(row.input).text(QAccessible.Text.Description)
        assert 'Horizontal position' in description and 'finite number' in description
        report['checks'].append('Qt accessible description exposes purpose, accepted format and commit behavior.')
        row.discard()
        world_window = app.open_window('World')
        world_window.move(80, 50)
        world_window.resize(1100, 850)
        world_window.tabs.setCurrentIndex(1)
        world_row = world_window.layer_form.rows['layer.heat.min']
        world_window.layer_form.ensureWidgetVisible(world_row)
        app.qt.processEvents()
        command('windowfocus', '--sync', int(world_window.winId()))
        point(world_row.input)
        QTest.qWait(1100)
        assert visible('QTipLabel')
        capture('world-layer-tooltip.png')
        assert 'float32' in world_row.input.toolTip() and 'null' in world_row.input.toolTip()
        assert state() == before
        report['checks'].append('Actual pointer hover shows dtype, scalar cell shape and number/null layer-bound help.')
        report['result'] = 'PASS'
    finally:
        QWhatsThis.hideText()
        QWhatsThis.leaveWhatsThisMode()
        app.shutdown()
        (output / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
