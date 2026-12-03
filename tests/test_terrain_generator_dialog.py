"""Explicit seeded terrain previews leave the entire live scene untouched."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from copy import deepcopy
import numpy as np
import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest

from simworld import Appearance, Position, World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.gui_terrain_generator import TerrainGeneratorDialog


@pytest.fixture
def desktop(tmp_path):
    world = World(14, 11, seed=79)
    world.define_terrain('ground', 0, color=(70, 140, 90))
    world.define_terrain('water', 3, color=(50, 90, 180), passable=False)
    world.define_layer('heat', default=2)
    world.spawn(Position(4, 5), Appearance((255, 0, 0), 7), name='marker')
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app.main.show()
    app.qt.processEvents()
    yield app
    app.shutdown()


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.resources['rng'].bit_generator.state), session.history.token,
            deepcopy(session.world._alloc.to_dict()), session.dirty, tuple(session.selection))


def dialog(app):
    window = TerrainGeneratorDialog(app)
    window.show()
    app.qt.processEvents()
    return window


def pixels(image):
    image = image.convertToFormat(QImage.Format.Format_RGBA8888)
    return np.frombuffer(image.constBits(), dtype=np.uint8).copy().reshape(image.height(), image.width(), 4)


@pytest.mark.parametrize('recipe', ['noise', 'blobs'])
def test_explicit_preview_is_deterministic_owned_colored_and_world_neutral(desktop, recipe):
    app, session = desktop, desktop.session
    before = snapshot(session)
    assert 'terrain' not in session.world.layers
    window = dialog(app)
    assert window.candidate is None and window._capture is None
    assert before == snapshot(session)
    window.recipe.setCurrentIndex(window.recipe.findData(recipe))
    window.seed.setText('17')
    QTest.mouseClick(window.preview_button, Qt.MouseButton.LeftButton)
    candidate = window.candidate
    assert candidate is not None and candidate.recipe == recipe and candidate.seed == 17
    assert candidate.data.shape == (11, 14) and candidate.data.dtype == np.int16
    assert not candidate.data.flags.writeable
    assert '14 × 11' in window.summary.text() and '17' in window.summary.text() and recipe in window.summary.text()
    assert not window.preview.pixmap().isNull() and window._image.size().width() == 14
    image = pixels(window._image)
    assert set(map(tuple, image[..., :3].reshape(-1, 3))) <= {(70, 140, 90), (50, 90, 180)}
    assert not np.any(np.all(image[..., :3] == (255, 0, 0), axis=-1))
    original = candidate.data.tobytes()
    assert window.preview_terrain()
    assert window.candidate is not candidate and window.candidate.data.tobytes() == original
    assert before == snapshot(session) and 'terrain' not in session.world.layers
    QTest.mouseClick(window.close_button, Qt.MouseButton.LeftButton)
    assert not window.isVisible() and before == snapshot(session)


@pytest.mark.parametrize('control,value', [
    ('recipe', 'blobs'), ('seed', '8'), ('base', 'water'), ('feature', 'ground'),
    ('scale', 21), ('octaves', 2), ('count', 5), ('radius_min', 1), ('radius_max', 7),
])
def test_every_control_change_invalidates_candidate_capture_and_display(desktop, control, value):
    window = dialog(desktop)
    assert window.preview_terrain() and window.candidate is not None and window._capture
    before = snapshot(desktop.session)
    widget = getattr(window, control)
    if control == 'recipe':
        widget.setCurrentIndex(widget.findData(value))
    elif control in ('base', 'feature'):
        widget.setCurrentText(value)
    elif control == 'seed':
        widget.setText(value)
    else:
        widget.setValue(value)
    assert window.candidate is None and window._capture is None and window._image is None
    assert window.preview.pixmap().isNull()
    assert before == snapshot(desktop.session)
    window.reject()


def test_only_recipe_specific_controls_are_visible(desktop):
    window = dialog(desktop)
    assert window.noise_controls.isVisible() and not window.blob_controls.isVisible()
    window.recipe.setCurrentIndex(window.recipe.findData('blobs'))
    assert window.blob_controls.isVisible() and not window.noise_controls.isVisible()
    assert window.scale.minimum() > 0 and window.scale.maximum() == 4096
    assert window.octaves.minimum() == 1 and window.octaves.maximum() == 8
    assert window.count.minimum() == 0 and window.count.maximum() == 1000
    window.reject()


@pytest.mark.parametrize('seed', ['', '-1', '+1', ' 1', '1 ', '1.5', '0x12', '1_000', 'True'])
def test_seed_rejects_non_decimal_or_negative_text_inline(desktop, seed):
    window = dialog(desktop)
    before = snapshot(desktop.session)
    window.seed.setText(seed)
    assert not window.preview_terrain() and window.candidate is None and window._capture is None
    assert 'Seed' in window.message.text() and window.isVisible()
    assert before == snapshot(desktop.session)
    window.reject()


def test_invalid_radius_or_terrain_metadata_clears_old_candidate_without_mutation(desktop):
    window = dialog(desktop)
    assert window.preview_terrain()
    window.recipe.setCurrentIndex(window.recipe.findData('blobs'))
    window.radius_min.setValue(8)
    window.radius_max.setValue(2)
    before = snapshot(desktop.session)
    assert not window.preview_terrain() and 'Radius' in window.message.text()
    assert before == snapshot(desktop.session) and window.candidate is None
    window.radius_min.setValue(1)
    cycle = []
    cycle.append(cycle)
    desktop.session.world.terrains.by_name['ground'].props['cycle'] = cycle
    before = snapshot(desktop.session)
    assert not window.preview_terrain() and 'cycle' in window.message.text().lower()
    assert before == snapshot(desktop.session) and window.candidate is None
    window.reject()


def test_preview_gate_invalidates_old_candidate_and_never_steps_live_world(desktop):
    window = dialog(desktop)
    assert window.preview_terrain()
    desktop.call(desktop.session.play)
    before = snapshot(desktop.session)
    assert window.candidate is None and not window.preview_button.isEnabled()
    assert not window.preview_terrain() and 'Edit' in window.message.text()
    assert before == snapshot(desktop.session)
    window.reject()


def test_replaced_world_requires_reopening_instead_of_using_old_form(desktop):
    window = dialog(desktop)
    assert window.preview_terrain()
    desktop.call(desktop.session.new_scene, 5, 4)
    before = snapshot(desktop.session)
    assert window.candidate is None and window._capture is None
    assert not window.preview_button.isEnabled()
    assert not window.preview_terrain() and 'reopen' in window.message.text().lower()
    assert before == snapshot(desktop.session)
    window.reject()


def test_no_registered_terrains_disables_preview_without_defining_live_data(desktop):
    for name in tuple(desktop.session.world.terrains.by_name):
        desktop.session.world.terrains.undefine(name)
    before = snapshot(desktop.session)
    window = dialog(desktop)
    assert not window.base.count() and not window.feature.count()
    assert not window.preview_button.isEnabled() and 'World first' in window.message.text()
    assert not window.preview_terrain() and window.candidate is None
    assert before == snapshot(desktop.session) and not desktop.session.world.terrains.by_name
    window.reject()


def test_closing_without_preview_does_not_allocate_or_draw_live_rng(desktop):
    before = snapshot(desktop.session)
    window = dialog(desktop)
    QTest.mouseClick(window.close_button, Qt.MouseButton.LeftButton)
    assert before == snapshot(desktop.session)
