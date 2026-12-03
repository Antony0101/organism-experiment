"""Applying the displayed terrain candidate is explicit, atomic and undoable."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import numpy as np
import pytest
pytest.importorskip('PySide6')

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from simworld import Appearance, Position, World
from simworld.actions import Move
from simworld.pathfinding import get_pathfinder
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.gui_terrain_generator import TerrainGeneratorDialog


@pytest.fixture
def desktop(tmp_path):
    world = World(14, 11, seed=79)
    world.define_terrain('ground', 0, color=(70, 140, 90))
    world.define_terrain('water', 3, color=(50, 90, 180), passable=False)
    world.define_terrain('unused', 9, color=(100, 100, 100))
    world.fill_terrain('unused')
    world.layers['terrain'].tooltip = 'Keep this annotation'
    world.layers['terrain'].props['nested'] = {'values': [1, 2]}
    world.define_layer('heat', dtype='float32', default=2).data[:] = np.arange(154).reshape(11, 14)
    entity = world.spawn(Position(4, 5), Appearance((255, 0, 0), 7), name='marker')
    world.events.emit('pending', amount=4)
    world.actions.submit(entity, Move(1, 0))
    world.commands.add(entity, Appearance((1, 2, 3), 1))
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app.session.select(entity)
    app.main.show()
    app.qt.processEvents()
    yield app
    app.shutdown()


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.resources['rng'].bit_generator.state), session.history.token,
            deepcopy(session.world._alloc.to_dict()), session.dirty, tuple(session.selection))


def queues(world):
    return tuple(world.events.queue), tuple(world.actions.queue), tuple(world.commands._ops)


def dialog(app):
    window = TerrainGeneratorDialog(app)
    window.show()
    app.qt.processEvents()
    window.base.setCurrentText('ground')
    window.feature.setCurrentText('water')
    window.scale.setValue(5)
    window.seed.setText('17')
    return window


def test_apply_button_requires_current_explicit_preview_and_controls_invalidate_it(desktop):
    window = dialog(desktop)
    before = snapshot(desktop.session)
    assert not window.apply_button.isEnabled()
    assert not window.apply_terrain() and 'Preview' in window.message.text()
    assert before == snapshot(desktop.session)
    assert window.preview_terrain() and window.apply_button.isEnabled()
    window.seed.setText('18')
    assert window.candidate is None and not window.apply_button.isEnabled()
    assert not window.apply_terrain() and before == snapshot(desktop.session)
    window.reject()


def test_apply_uses_displayed_bytes_once_and_preserves_references_metadata_queues_and_rng(desktop, monkeypatch):
    app, session = desktop, desktop.session
    world = session.world
    layer, array, heat, rng = world.layers['terrain'], world.layers['terrain'].data, world.layers['heat'].data, world.rng
    metadata = deepcopy({name: value for name, value in vars(layer).items() if name != 'data'})
    refs = {(entity, name): component for entity in world.entities()
            for name, component in world.components_of(entity).items()}
    before, pending = snapshot(session), queues(world)
    finder = get_pathfinder(world)
    world.find_path((0, 0), (13, 10))
    assert finder._grids is not None
    window = dialog(app)
    assert window.preview_terrain()
    candidate = window.candidate.data.copy()

    def forbidden_regeneration(*args, **kwargs):
        raise AssertionError('Apply must use the displayed candidate without generating again')

    monkeypatch.setattr('simworld.editor.gui_terrain_generator.terrain_preview', forbidden_regeneration)
    QTest.mouseClick(window.apply_button, Qt.MouseButton.LeftButton)
    assert not app.last_error and window.result() == QDialog.DialogCode.Accepted
    assert np.array_equal(world.layers['terrain'].data, candidate)
    assert world.layers['terrain'] is layer and layer.data is array
    assert world.layers['heat'].data is heat and world.rng is rng
    assert {name: value for name, value in vars(layer).items() if name != 'data'} == metadata
    assert queues(world) == pending and before[2] == rng.bit_generator.state
    assert len(session.history) == 1 and session.history.undo_label == 'Apply generated terrain'
    assert finder._grids is None
    assert world.nearby((4, 5), .1) == list(session.selection)
    for (entity, name), component in refs.items():
        assert world.get(entity, name) is component
    after = snapshot(session)
    app.call(session.undo)
    assert before == snapshot(session) and queues(world) == pending
    assert layer.data is array and world.layers['heat'].data is heat and world.rng is rng
    app.call(session.redo)
    assert after == snapshot(session) and queues(world) == pending
    assert np.array_equal(layer.data, candidate)
    assert window.apply_terrain()  # A second accepted-dialog callback is harmless.
    assert after == snapshot(session)


def test_apply_without_existing_terrain_layer_creates_only_it_and_undo_removes_it(desktop):
    app, session = desktop, desktop.session
    world = session.world
    world.layers.pop('terrain')
    world._paths_changed()
    before, pending = snapshot(session), queues(world)
    window = dialog(app)
    assert window.preview_terrain() and 'terrain' not in world.layers
    expected = window.candidate.data.copy()
    assert window.apply_terrain()
    assert set(world.layers) == {'heat', 'terrain'} and np.array_equal(world.layers['terrain'].data, expected)
    assert len(session.history) == 1 and queues(world) == pending
    app.call(session.undo)
    assert 'terrain' not in world.layers and before == snapshot(session)
    app.call(session.redo)
    assert np.array_equal(world.layers['terrain'].data, expected) and queues(world) == pending


@pytest.mark.parametrize('stale', ['metadata', 'dimensions', 'document'])
def test_stale_capture_rejects_apply_before_any_mutation(desktop, monkeypatch, stale):
    window = dialog(desktop)
    assert window.preview_terrain() and window.apply_button.isEnabled()
    session = desktop.session
    if stale == 'metadata':
        session.world.terrains.by_name['ground'].props['changed'] = True
    elif stale == 'dimensions':
        monkeypatch.setattr(session.world.settings, 'width', 15)
    else:
        monkeypatch.setattr(session, 'document_id', 'another-document')
    before, pending = snapshot(session), queues(session.world)
    assert window.update_apply_state() and not window.apply_button.isEnabled()
    assert not window.apply_terrain() and window.message.text()
    assert before == snapshot(session) and queues(session.world) == pending
    window.reject()


def test_replaced_world_and_preview_mode_cannot_apply_old_candidate(desktop):
    window = dialog(desktop)
    assert window.preview_terrain()
    desktop.call(desktop.session.play)
    before = snapshot(desktop.session)
    assert not window.apply_button.isEnabled() and not window.apply_terrain()
    assert before == snapshot(desktop.session)
    desktop.call(desktop.session.stop)
    assert window.preview_terrain()
    desktop.call(desktop.session.new_scene, 5, 4)
    before = snapshot(desktop.session)
    assert not window.apply_button.isEnabled() and not window.apply_terrain()
    assert 'reopen' in window.message.text().lower() and before == snapshot(desktop.session)
    window.reject()


def test_readonly_terrain_error_is_inline_and_preserves_undo_redo_and_world(desktop):
    app, session = desktop, desktop.session
    entity = session.primary
    app.call(session.rename_entity, entity, 'temporary')
    app.call(session.undo)
    assert session.history.can_redo
    window = dialog(app)
    assert window.preview_terrain()
    array = session.world.layers['terrain'].data
    array.setflags(write=False)
    before, pending = snapshot(session), queues(session.world)
    assert not window.apply_terrain() and window.isVisible()
    assert window.message.text() and ('writ' in window.message.text().lower() or 'read' in window.message.text().lower())
    assert before == snapshot(session) and queues(session.world) == pending and session.history.can_redo
    assert session.world.layers['terrain'].data is array and not array.flags.writeable
    array.setflags(write=True)
    window.reject()


def test_close_after_preview_preserves_scene_and_all_pending_requests(desktop):
    before, pending = snapshot(desktop.session), queues(desktop.session.world)
    window = dialog(desktop)
    assert window.preview_terrain() and window.apply_button.isEnabled()
    QTest.mouseClick(window.close_button, Qt.MouseButton.LeftButton)
    assert window.result() == QDialog.DialogCode.Rejected
    assert before == snapshot(desktop.session) and queues(desktop.session.world) == pending
