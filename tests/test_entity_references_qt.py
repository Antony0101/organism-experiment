"""Reference controls retain full generational IDs and expose explicit repair."""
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
from simworld.editor.gui_entity_reference import EntityReferenceDialog
from simworld.editor.gui_qt import DesktopApp, ValueRow


def allocate_generation(world, generation, name, position):
    index = len(world._alloc.generations)
    world._alloc.generations.append(generation)
    world._alloc.alive.append(False)
    world._alloc.free.append(index)
    return world.spawn(Position(*position), name=name)


@pytest.fixture
def desktop(tmp_path):
    @component(name='ReferenceProbe', category='tests')
    class ReferenceProbe:
        target: 'Entity' = 0
        explicit: int = prop(0, widget='entity')

    world = World(12, 10, seed=7)
    ancestor = world.spawn(Position(1, 1), name='ancestor')
    owner = world.spawn(Position(3, 3), Parent(ancestor), ReferenceProbe(), name='owner')
    normal = world.spawn(Position(8, 7), name='named target')
    empty = world.spawn(name='empty target')
    child = world.spawn(Position(4, 4), Parent(owner), name='child')
    high53 = allocate_generation(world, (1 << 22) + 7, 'beyond float precision', (9, 2))
    high64 = allocate_generation(world, (1 << 34) + 7, 'beyond uint64 precision', (10, 8))
    world.get(owner, 'ReferenceProbe').target = normal
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app._reference_ids = ancestor, owner, normal, empty, child, high53, high64
    app.session.select(owner)
    app.main.show()
    app._reference_window = app.open_window('Entities')
    app.qt.processEvents()
    yield app
    app.shutdown()
    COMPONENTS._items.pop('ReferenceProbe', None)


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world), session.history.token,
            deepcopy(session.world.resources['rng'].bit_generator.state), tuple(session.selection), session.dirty)


def reference_row(app, field='target', component='ReferenceProbe'):
    return app._reference_window.form.rows[f'entity.{app._reference_ids[1]}.{component}.{field}']


def picker(app, current=0, exclude=None):
    window = EntityReferenceDialog(app, current, exclude=exclude)
    window.show()
    app.qt.processEvents()
    return window


def target_item(window, entity):
    return next(window.targets.topLevelItem(index) for index in range(window.targets.topLevelItemCount())
                if window.targets.topLevelItem(index).text(1) == str(entity))


def test_live_and_none_statuses_are_readable_without_model_changes(desktop):
    app = desktop
    before = snapshot(app.session)
    live, none = reference_row(app), reference_row(app, 'explicit')
    assert 'named target' in live.reference_status.text()
    assert str(app._reference_ids[2]) in live.reference_status.text()
    assert 'none' in none.reference_status.text().casefold()
    assert live.reference_button.isEnabled() and live.clear_reference_button.isEnabled()
    assert live.frame_reference_button.isEnabled() and not none.frame_reference_button.isEnabled()
    app.refresh()
    assert before == snapshot(app.session)


def test_picker_searches_names_and_full_ids_without_selecting_or_editing_scene(desktop):
    app = desktop
    before = snapshot(app.session)
    window = picker(app)
    window.search.setText('NaMeD tArGeT')
    assert window.targets.topLevelItemCount() == 2  # Explicit none/clear remains available.
    item = target_item(window, app._reference_ids[2])
    assert 'named target' in item.text(0) and item.text(1) == str(app._reference_ids[2])
    window.search.setText(str(app._reference_ids[6]))
    assert window.targets.topLevelItemCount() == 2
    assert target_item(window, app._reference_ids[6]).text(1) == str(app._reference_ids[6])
    window.cancel_button.click()
    assert before == snapshot(app.session)


@pytest.mark.parametrize('index,minimum', [(5, 2 ** 53), (6, 2 ** 64)])
def test_picker_keeps_large_full_ids_as_strings_and_returns_exact_python_int(desktop, index, minimum):
    app, session = desktop, desktop.session
    entity = app._reference_ids[index]
    assert entity > minimum
    before = snapshot(session)
    window = picker(app)
    item = target_item(window, entity)
    assert item.data(0, Qt.ItemDataRole.UserRole) == str(entity)
    window.targets.setCurrentItem(item)
    QTest.mouseClick(window.apply_button, Qt.MouseButton.LeftButton)
    assert window.result() == QDialog.DialogCode.Accepted
    assert type(window.selected_id) is int and window.selected_id == entity
    assert before == snapshot(session)


@pytest.mark.parametrize('index', [5, 6])
def test_actual_choose_target_commits_large_id_once_and_undo_restores_exact_state(desktop, index):
    app, session, row = desktop, desktop.session, reference_row(desktop)
    before, seen = snapshot(session), []
    desired = app._reference_ids[index]

    def choose():
        window = row.reference_dialog
        seen.append(window)
        assert app._modal_depth == 1
        window.targets.setCurrentItem(target_item(window, desired))
        window.apply_button.click()

    QTimer.singleShot(0, choose)
    QTest.mouseClick(row.reference_button, Qt.MouseButton.LeftButton)
    assert seen and app._modal_depth == 0 and not app.last_error
    assert session.world.get(app._reference_ids[1], 'ReferenceProbe').target == desired
    assert row.input.text() == str(desired) and str(desired) in row.reference_status.text()
    assert len(session.history) == 1
    after = snapshot(session)
    app.call(session.undo)
    assert not app.last_error and before == snapshot(session)
    app.call(session.redo)
    assert not app.last_error and after == snapshot(session)


def test_cancel_picker_keeps_invalid_pending_text_and_draft(desktop):
    app, row = desktop, reference_row(desktop)
    row.input.setText('not a full id')
    before, seen = snapshot(app.session), []

    def cancel():
        seen.append(row.reference_dialog)
        row.reference_dialog.search.setText('child')
        row.reference_dialog.cancel_button.click()

    QTimer.singleShot(0, cancel)
    row.choose_reference()
    assert seen and row.pending and row.input.text() == 'not a full id'
    assert row.error.text() and app.drafts[row.key] is row and before == snapshot(app.session)


def test_stale_generation_is_missing_and_never_resolves_to_replacement_slot(desktop):
    app, session = desktop, desktop.session
    old = app._reference_ids[2]
    session.world.despawn(old)
    replacement = session.world.spawn(Position(8, 7), name='replacement target')
    assert replacement != old and (replacement & ((1 << 32) - 1)) == (old & ((1 << 32) - 1))
    before = snapshot(session)
    app.refresh()
    row = reference_row(app)
    assert row.input.text() == str(old) and 'missing' in row.reference_status.text().casefold()
    assert str(old) in row.reference_status.text() and not row.frame_reference_button.isEnabled()
    window = picker(app, old)
    ids = [window.targets.topLevelItem(index).data(0, Qt.ItemDataRole.UserRole)
           for index in range(window.targets.topLevelItemCount())]
    assert str(old) not in ids and str(replacement) in ids
    window.reject()
    assert before == snapshot(session)


@pytest.mark.parametrize('text', ['-1', '3.5', 'true', '1e10', '999999999999999999999999'])
def test_invalid_or_missing_reference_draft_is_inline_and_cannot_commit(desktop, text):
    app, row = desktop, reference_row(desktop)
    before = snapshot(app.session)
    row.input.setText(text)
    assert row.error.text() and row.pending
    row.commit()
    assert app.last_error and row.error.text() and row.input.text() == text
    assert before == snapshot(app.session)


@pytest.mark.parametrize('invalid', [False, 0.0])
def test_existing_invalid_reference_is_visible_and_clear_is_undoable_repair(desktop, invalid):
    app, session = desktop, desktop.session
    component = session.world.get(app._reference_ids[1], 'ReferenceProbe')
    component.target = invalid
    app.refresh()
    row = reference_row(app)
    before = snapshot(session)
    assert 'invalid' in row.reference_status.text().casefold()
    assert not row.frame_reference_button.isEnabled()
    QTest.mouseClick(row.clear_reference_button, Qt.MouseButton.LeftButton)
    assert not app.last_error and component.target == 0 and type(component.target) is int
    assert len(session.history) == 1
    app.call(session.undo)
    assert not app.last_error and component.target == invalid and type(component.target) is type(invalid)
    assert before == snapshot(session)


@pytest.mark.parametrize('repair', ['clear_zero', 'choose_same_live_id'])
def test_numeric_string_model_reference_stays_invalid_until_explicit_undoable_repair(desktop, repair):
    app, session = desktop, desktop.session
    component = session.world.get(app._reference_ids[1], 'ReferenceProbe')
    desired = 0 if repair == 'clear_zero' else app._reference_ids[2]
    component.target = str(desired)
    app.refresh()
    row = reference_row(app)
    before = snapshot(session)
    assert not row.pending and row.input.text() == str(desired)
    assert 'invalid' in row.reference_status.text().casefold()
    assert not row.frame_reference_button.isEnabled()
    if repair == 'clear_zero':
        row.clear_reference_button.click()
    else:
        def choose():
            window = row.reference_dialog
            window.targets.setCurrentItem(target_item(window, desired))
            window.apply_button.click()

        QTimer.singleShot(0, choose)
        row.reference_button.click()
    assert not app.last_error and type(component.target) is int and component.target == desired
    assert len(session.history) == 1
    app.call(session.undo)
    assert not app.last_error and type(component.target) is str and component.target == str(desired)
    assert before == snapshot(session)


def test_picker_rechecks_liveness_before_accepting_a_target_that_was_deleted(desktop):
    app, session = desktop, desktop.session
    window = picker(app)
    entity = app._reference_ids[6]
    window.targets.setCurrentItem(target_item(window, entity))
    session.world.despawn(entity)
    before = snapshot(session)
    window.accept_target()
    assert window.isVisible() and 'alive' in window.error.text().casefold()
    assert before == snapshot(session)
    window.reject()


def test_clear_reference_commits_zero_with_one_undo(desktop):
    app, session, row = desktop, desktop.session, reference_row(desktop)
    before = snapshot(session)
    row.clear_reference_button.click()
    assert not app.last_error and session.world.get(app._reference_ids[1], 'ReferenceProbe').target == 0
    assert 'none' in row.reference_status.text().casefold() and len(session.history) == 1
    app.call(session.undo)
    assert not app.last_error and before == snapshot(session)


def test_parent_clear_removes_parent_without_stale_getter_error_and_roundtrips(desktop):
    app, session = desktop, desktop.session
    row = reference_row(app, 'entity', 'Parent')
    before = snapshot(session)
    row.clear_reference_button.click()
    assert not app.last_error and 'Parent' not in session.world.components_of(app._reference_ids[1])
    assert len(session.history) == 1
    after = snapshot(session)
    app.call(session.undo)
    assert not app.last_error and before == snapshot(session)
    app.call(session.redo)
    assert not app.last_error and after == snapshot(session)


def test_parent_picker_excludes_self_and_cycle_draft_is_rejected(desktop):
    app, session = desktop, desktop.session
    row = reference_row(app, 'entity', 'Parent')
    seen, before = [], snapshot(session)

    def cancel():
        window = row.reference_dialog
        seen.append(window)
        ids = [window.targets.topLevelItem(index).data(0, Qt.ItemDataRole.UserRole)
               for index in range(window.targets.topLevelItemCount())]
        assert str(app._reference_ids[1]) not in ids
        window.cancel_button.click()

    QTimer.singleShot(0, cancel)
    row.choose_reference()
    assert seen
    row.input.setText(str(app._reference_ids[4]))
    assert 'cycle' in row.error.text().casefold()
    row.commit()
    assert app.last_error and 'cycle' in row.error.text().casefold() and before == snapshot(session)


def test_frame_reference_centers_camera_without_changing_model_history_or_selection(desktop):
    app, session, row = desktop, desktop.session, reference_row(desktop)
    before = snapshot(session)
    camera = session.viewport.camera
    camera.cx, camera.cy = 1., 1.
    QTest.mouseClick(row.frame_reference_button, Qt.MouseButton.LeftButton)
    assert not app.last_error and (camera.cx, camera.cy) == (8, 7)
    assert before == snapshot(session)


def test_frame_pending_reference_is_view_only_and_retains_uncommitted_text(desktop):
    app, session, row = desktop, desktop.session, reference_row(desktop)
    row.input.setText(str(app._reference_ids[6]))
    before = snapshot(session)
    row.frame_reference_button.click()
    assert (session.viewport.camera.cx, session.viewport.camera.cy) == (10, 8)
    assert row.pending and row.input.text() == str(app._reference_ids[6])
    assert session.world.get(app._reference_ids[1], 'ReferenceProbe').target == app._reference_ids[2]
    assert before == snapshot(session)


def test_live_target_without_position_can_be_chosen_but_cannot_be_framed(desktop):
    app, session = desktop, desktop.session
    component = session.world.get(app._reference_ids[1], 'ReferenceProbe')
    component.target = app._reference_ids[3]
    app.refresh()
    row = reference_row(app)
    before = snapshot(session)
    assert 'empty target' in row.reference_status.text() and not row.frame_reference_button.isEnabled()
    window = picker(app)
    assert row.reference_button.isEnabled() and target_item(window, app._reference_ids[3])
    window.reject()
    assert before == snapshot(session)


def test_preview_disables_reference_edits_but_allows_view_only_frame(desktop):
    app, session = desktop, desktop.session
    app.call(session.play)
    row = reference_row(app)
    assert not row.reference_button.isEnabled() and not row.clear_reference_button.isEnabled()
    assert row.frame_reference_button.isEnabled() and row.input.isReadOnly()
    before = snapshot(session)
    row.frame_reference_button.click()
    assert before == snapshot(session)


def test_readonly_reference_row_retains_frame_but_disables_choose_and_clear(desktop):
    app = desktop
    row = ValueRow(app, 'readonly.reference', 'Readonly reference', 'entity',
                   lambda: app._reference_ids[2], lambda value: pytest.fail('Readonly reference setter called'),
                   readonly=True, parent=app.main)
    info = deepcopy(reference_row(app).field_info)
    info.readonly = True
    row.set_metadata(info)
    before = snapshot(app.session)
    assert not row.reference_button.isEnabled() and not row.clear_reference_button.isEnabled()
    assert row.frame_reference_button.isEnabled()
    row.frame_reference_button.click()
    assert before == snapshot(app.session)
    row.deleteLater()
