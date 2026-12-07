"""Final desktop disposal releases owned Qt trees without closing QApplication."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import gc
import weakref

import pytest
pytest.importorskip('PySide6')

from PySide6.QtCore import QCoreApplication, QEvent, QSettings
from PySide6.QtWidgets import QApplication

from simworld import Appearance, Brain, Position, World
from simworld.editor import EditorSession, world_fingerprint
from simworld.editor.gui_brain_config import BrainConfigDialog
from simworld.editor.gui_entity_reference import EntityReferenceDialog
from simworld.editor.gui_qt import DesktopApp, ROLES
from simworld.editor.gui_rule_conditions import RuleConditionsDialog


def flush_disposal(qt):
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qt.processEvents()
    gc.collect()


def test_repeated_shutdown_collects_desktops_and_owned_windows_without_top_level_growth(tmp_path):
    qt = QApplication.instance() or QApplication([])
    flush_disposal(qt)
    baseline = len(qt.topLevelWidgets())

    def create_and_shutdown(index):
        world = World(8, 6)
        entity = world.spawn(Position(2, 3), Appearance(), Brain())
        session = EditorSession(world)
        session.select(entity)
        app = DesktopApp(session, settings=QSettings(str(tmp_path / f'{index}.ini'), QSettings.Format.IniFormat))
        app.main.show()
        for role in ROLES[1:]:
            app.open_window(role)
        entities = app.windows['Entities']
        brain = BrainConfigDialog(app, entity, entities)
        brain.show()
        conditions = RuleConditionsDialog(app, {'rules': [{'when': 'x >= 0', 'do': {'action': 'move'}}]}, brain)
        conditions.show()
        conditions.reject()
        brain.reject()
        reference = EntityReferenceDialog(app, 0, parent=entities)
        reference.show()
        reference.reject()
        row = entities.form.rows[f'entity.{entity}.Position.x']
        row.input.setText('7')
        assert row.pending and app.drafts
        qt.processEvents()
        before = world_fingerprint(world)
        app.timer.start()
        app.shutdown()
        app.shutdown()  # A second call must not touch deleted/scheduled widgets.
        assert app._closed and not app.timer.isActive()
        assert not session._listeners and not app.controller._listeners
        assert app.settings.contains('Simulation/geometry')
        assert app.settings.contains('Entities/geometry')
        assert world_fingerprint(world) == before
        assert QApplication.instance() is qt
        return weakref.ref(app), tuple(weakref.ref(window) for window in app.windows.values()), weakref.ref(brain)

    for index in range(4):
        app_ref, windows, dialog_ref = create_and_shutdown(index)
        flush_disposal(qt)
        assert app_ref() is None, 'A closed DesktopApp is retained by its Qt signal/widget trees'
        assert all(window() is None for window in windows) and dialog_ref() is None
        assert len(qt.topLevelWidgets()) == baseline
        assert QApplication.instance() is qt
