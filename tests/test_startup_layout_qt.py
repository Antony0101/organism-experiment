"""A fresh-layout launch bypasses placement while retaining saved work and prefs."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QMainWindow

from simworld import Position, World
from simworld.editor import EditorSession, world_fingerprint
from simworld.editor.gui_qt import DesktopApp


@pytest.mark.parametrize('restore_layout', (False, True))
def test_launch_layout_policy_preserves_scene_and_auxiliary_preferences(tmp_path, restore_layout):
    world = World(12, 10, seed=7)
    world.spawn(Position(3, 4), name='Retained world')
    session = EditorSession(world)
    settings = QSettings(str(tmp_path / 'desktop.ini'), QSettings.IniFormat)
    app = DesktopApp(session, settings=settings, recovery_root=tmp_path / 'recovery')
    saved = QMainWindow()
    saved.resize(500, 400)
    saved.move(90, 70)
    geometry = saved.saveGeometry()
    settings.setValue('Simulation/geometry', geometry)
    settings.setValue('World/geometry', geometry)
    settings.setValue('World/visible', True)
    recovery_marker = tmp_path / 'recovery/keep.txt'
    recovery_marker.parent.mkdir()
    recovery_marker.write_text('Keep recovery data')
    before = (world_fingerprint(world), session.history.token, deepcopy(world.rng.bit_generator.state), session.dirty)
    observed, errors = [], []

    def inspect():
        try:
            assert app.main.isVisible() and not app.main.isMinimized()
            assert ('World' in app.windows) == restore_layout
            assert settings.value('World/visible', type=bool) is True
            assert settings.value('World/geometry') == geometry
            observed.append(True)
        except BaseException as error:
            errors.append(error)
        finally:
            app.qt.quit()

    QTimer.singleShot(80, app.main, inspect)
    try:
        assert app.run(restore_layout=restore_layout) == 0
        assert observed and not errors, errors
        assert recovery_marker.read_text() == 'Keep recovery data'
        assert before == (world_fingerprint(world), session.history.token, world.rng.bit_generator.state, session.dirty)
        assert app._closed
    finally:
        app.shutdown()
        saved.deleteLater()
