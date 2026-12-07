"""A common field edit commits once for its captured, validated selection."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import pytest
pytest.importorskip('PySide6')

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from simworld import Position, World
from simworld.components import Parent
from simworld.registry import COMPONENTS, component, prop
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.gui_multi_fields import MultiFieldDialog


@pytest.fixture
def desktop(tmp_path):
    @component(name='MultiEditProbe', category='tests')
    class MultiEditProbe:
        whole: int = prop(3, min=1, max=9)
        ratio: float = prop(.5, min=0, max=1)
        payload: dict = prop(default_factory=dict)
        notes: list = prop(default_factory=list)
        locked: str = prop('fixed', widget='readonly')

    world = World(12, 10, seed=7)
    parent = world.spawn(Position(1, 1), name='parent')
    first = world.spawn(Position(2, 3), Parent(parent), MultiEditProbe(3, .5, {'a': [1]}, ['first']), name='first')
    second = world.spawn(Position(4, 3), Parent(parent), MultiEditProbe(9, .5, {'a': [2]}, ['second']), name='second')
    child = world.spawn(Position(6, 3), Parent(first), name='child')
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app._multi_targets, app._multi_child, app._multi_class = (first, second), child, MultiEditProbe
    app.session.select([first, second])
    app.main.show()
    app._multi_window = app.open_window('Entities')
    app.qt.processEvents()
    yield app
    app.shutdown()
    COMPONENTS._items.pop('MultiEditProbe', None)


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world), session.history.token,
            deepcopy(session.world.resources['rng'].bit_generator.state), tuple(session.selection), session.dirty)


def field_for(app, name, component='MultiEditProbe'):
    return next(field for field in app._multi_window.multi_model.fields
                if field.component == component and field.name == name)


def dialog(app, name='whole', component='MultiEditProbe'):
    window = MultiFieldDialog(app, field_for(app, name, component))
    window.show()
    app.qt.processEvents()
    return window


def test_mixed_value_starts_empty_and_common_value_is_explicitly_prefilled(desktop):
    before = snapshot(desktop.session)
    mixed = dialog(desktop)
    assert mixed.input.text() == '' and 'mixed' in mixed.input.placeholderText().casefold()
    assert mixed.hint.text() and '1' in mixed.hint.text() and '9' in mixed.hint.text()
    mixed.reject()
    common = dialog(desktop, 'ratio')
    assert common.input.text() == '0.5'
    QTest.mouseClick(common.cancel_button, Qt.MouseButton.LeftButton)
    assert before == snapshot(desktop.session)


def test_actual_edit_all_button_opens_shared_dialog_and_cancel_is_neutral(desktop):
    app, window = desktop, desktop._multi_window
    row = next(index for index in range(window.multi_fields.rowCount())
               if window.multi_fields.item(index, 0).text() == 'MultiEditProbe.whole')
    button = window.multi_fields.cellWidget(row, 2)
    assert button.objectName() == 'multi.MultiEditProbe.whole' and '2' in button.text()
    before, seen = snapshot(app.session), []

    def cancel():
        seen.append(window.shared_dialog)
        assert app._modal_depth == 1 and window.shared_dialog.isVisible()
        window.shared_dialog.cancel_button.click()

    QTimer.singleShot(0, cancel)
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    assert seen and app._modal_depth == 0 and before == snapshot(app.session)


@pytest.mark.parametrize('field,text', [('whole', '0'), ('whole', '10'), ('whole', '3.5'),
                                       ('ratio', 'nan'), ('ratio', '2'), ('payload', '{bad'),
                                       ('payload', '[]'), ('notes', '{}')])
def test_invalid_numeric_or_structured_value_stays_open_and_changes_nothing(desktop, field, text):
    window = dialog(desktop, field)
    before = snapshot(desktop.session)
    window.input.setText(text)
    assert not window.apply_changes() and window.error.text() and window.isVisible()
    assert window.input.text() == text and before == snapshot(desktop.session)
    window.reject()


def test_valid_edit_changes_every_target_in_one_exact_undo_and_redo(desktop):
    app, session = desktop, desktop.session
    refs = {entity: session.world.get(entity, 'MultiEditProbe') for entity in app._multi_targets}
    before = snapshot(session)
    window = dialog(app)
    window.input.setText('5')
    QTest.mouseClick(window.apply_button, Qt.MouseButton.LeftButton)
    assert window.result() == QDialog.DialogCode.Accepted and not window.error.text()
    assert len(session.history) == 1
    for entity in app._multi_targets:
        assert session.world.get(entity, 'MultiEditProbe') is refs[entity]
        assert refs[entity].whole == 5
    after = snapshot(session)
    app.call(session.undo)
    assert before == snapshot(session)
    app.call(session.redo)
    assert after == snapshot(session)


def test_structured_values_are_independent_between_targets_and_roundtrip_exactly(desktop):
    app, session = desktop, desktop.session
    before = snapshot(session)
    window = dialog(app, 'payload')
    window.input.setText('{"nested": [7, 8]}')
    window.apply_changes()
    assert window.result() == QDialog.DialogCode.Accepted and not desktop.last_error
    first, second = (session.world.get(entity, 'MultiEditProbe') for entity in app._multi_targets)
    assert first.payload == second.payload == {'nested': [7, 8]}
    assert first.payload is not second.payload and first.payload['nested'] is not second.payload['nested']
    app.call(session.undo)
    assert before == snapshot(session)
    app.call(session.redo)
    first.payload['nested'].append(9)
    assert second.payload == {'nested': [7, 8]}


@pytest.mark.parametrize('stale', ['secondary_base', 'secondary_instance', 'missing_component', 'dead_entity', 'class', 'selection', 'world'])
def test_changed_secondary_target_identity_or_context_rejects_every_target(desktop, monkeypatch, stale):
    app, session = desktop, desktop.session
    first, second = app._multi_targets
    window = dialog(app)
    window.input.setText('5')
    if stale == 'secondary_base':
        session.world.get(second, 'MultiEditProbe').whole = 6
    elif stale == 'secondary_instance':
        session.world.add(second, app._multi_class(9, .5, {'a': [2]}, ['second']))
    elif stale == 'missing_component':
        session.world.remove(second, 'MultiEditProbe')
    elif stale == 'dead_entity':
        session.world.despawn(second)
    elif stale == 'class':
        monkeypatch.setattr(COMPONENTS.get('MultiEditProbe'), 'cls', type('ReplacementProbe', (), {}))
    elif stale == 'selection':
        app.call(session.select, [second, first])
    else:
        app.call(session.new_scene, 5, 4)
    before = snapshot(session)
    assert not window.apply_changes() and window.error.text() and window.isVisible()
    assert before == snapshot(session)
    if stale != 'world':
        assert session.world.get(first, 'MultiEditProbe').whole == 3
    window.reject()


def test_pending_old_primary_draft_blocks_multi_edit_without_discarding_it(desktop):
    app, session, entities = desktop, desktop.session, desktop._multi_window
    first, second = app._multi_targets
    app.call(session.select, first)
    old = entities.form.rows[f'entity.{first}.MultiEditProbe.whole']
    old.input.setText('7')
    app.call(session.select, [first, second])
    window = dialog(app)
    window.input.setText('5')
    before = snapshot(session)
    assert not window.apply_changes() and 'draft' in window.error.text().casefold()
    assert old.pending and old.input.text() == '7' and app.drafts[old.key] is old
    assert before == snapshot(session)
    window.reject()


def test_common_same_value_is_a_noop_without_new_history(desktop):
    window = dialog(desktop, 'ratio')
    before = snapshot(desktop.session)
    window.apply_changes()
    assert window.result() == QDialog.DialogCode.Accepted and not desktop.last_error
    assert before == snapshot(desktop.session) and len(desktop.session.history) == 0


def test_preview_guard_prevents_applying_an_already_open_multi_dialog(desktop):
    window = dialog(desktop)
    window.input.setText('5')
    desktop.call(desktop.session.play)
    before = snapshot(desktop.session)
    assert not window.apply_changes() and window.error.text()
    assert before == snapshot(desktop.session)
    window.reject()


def test_parent_cycle_on_one_target_rejects_whole_batch(desktop):
    window = dialog(desktop, 'entity', 'Parent')
    window.input.setText(str(desktop._multi_child))
    before = snapshot(desktop.session)
    assert not window.apply_changes() and 'cycle' in window.error.text().casefold()
    assert before == snapshot(desktop.session)
    window.reject()
