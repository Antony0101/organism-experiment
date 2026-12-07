"""Multi-selection describes shared data without presenting primary-only edits."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import pytest
pytest.importorskip('PySide6')

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest

from simworld import Appearance, Brain, Position, World
from simworld.modules.metabolism import Energy
from simworld.modules.movement import Mover
from simworld.registry import COMPONENTS, component, prop
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    @component(name='MultiSelectionProbe', category='tests')
    class MultiSelectionProbe:
        payload: object = None
        amount: int = 1
        labels: list = prop(default_factory=list)

    world = World(12, 10, seed=7)
    first = world.spawn(Position(2, 3), Appearance((20, 40, 60), 2), Energy(7.5, 80),
                        Brain('random_walk', {'step': 2}), MultiSelectionProbe(None, 3, ['same']), name='first')
    second = world.spawn(Position(4, 3), Appearance((20, 40, 60), 2), Energy(7.5, 80),
                         Mover(1, 0), MultiSelectionProbe(None, 9, ['same']), name='second')
    third = world.spawn(Position(6, 3), Appearance((20, 40, 60), 4), Energy(7.5, 80),
                        MultiSelectionProbe({'n': 1}, 3, ['same']), name='third')
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app._selection_test_entities = first, second, third
    app.session.select(first)
    app.main.show()
    app._selection_window = app.open_window('Entities')
    app._selection_window.activateWindow()
    QTest.qWait(30)
    app.qt.processEvents()
    yield app
    app.shutdown()
    COMPONENTS._items.pop('MultiSelectionProbe', None)


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world), session.history.token,
            deepcopy(session.world.resources['rng'].bit_generator.state), session.dirty)


def field_for(window, component, name):
    return next(field for field in window.multi_model.fields if field.component == component and field.name == name)


def table_row(window, component, name):
    label = f'{component}.{name}'
    return next(index for index in range(window.multi_fields.rowCount())
                if window.multi_fields.item(index, 0).text() == label)


def test_common_fields_are_readonly_with_explicit_mixed_values_and_no_primary_form(desktop):
    app, session, window = desktop, desktop.session, desktop._selection_window
    first, second, _ = app._selection_test_entities
    before = snapshot(session)
    app.call(session.select, [first, second])
    assert not app.last_error and window.multi_fields.isVisible() and not window.form.rows
    assert tuple(window.multi_model.entities) == (first, second)
    assert [component.name for component in window.multi_model.components][:3] == ['Position', 'Appearance', 'Energy']
    x = field_for(window, 'Position', 'x')
    assert x.mixed and x.values == (2, 4)
    assert window.multi_fields.item(table_row(window, 'Position', 'x'), 1).text() == '<mixed>'
    energy = field_for(window, 'Energy', 'value')
    assert not energy.mixed and energy.value == 7.5 and energy.values == (7.5, 7.5)
    assert window.multi_fields.item(table_row(window, 'Energy', 'value'), 1).text() == '7.5'
    for row in range(window.multi_fields.rowCount()):
        for column in range(2):
            assert not window.multi_fields.item(row, column).flags() & Qt.ItemFlag.ItemIsEditable
    assert not window.add_button.isEnabled() and not window.remove_button.isEnabled()
    assert not window.reset_component_button.isEnabled()
    assert 'shared' in window.selection_note.text().casefold()
    assert str(first) in window.identity.text() and str(second) in window.identity.text()
    assert before == snapshot(session)


def test_equal_none_is_not_confused_with_mixed_none_and_non_none(desktop):
    app, session, window = desktop, desktop.session, desktop._selection_window
    first, second, third = app._selection_test_entities
    before = snapshot(session)
    app.call(session.select, [first, second])
    payload = field_for(window, 'MultiSelectionProbe', 'payload')
    assert not payload.mixed and payload.value is None and payload.values == (None, None)
    assert window.multi_fields.item(table_row(window, 'MultiSelectionProbe', 'payload'), 1).text() in ('null', 'None')
    app.call(session.select, [first, third])
    payload = field_for(window, 'MultiSelectionProbe', 'payload')
    assert payload.mixed and payload.value is None and payload.values == (None, {'n': 1})
    assert window.multi_fields.item(table_row(window, 'MultiSelectionProbe', 'payload'), 1).text() == '<mixed>'
    amount = field_for(window, 'MultiSelectionProbe', 'amount')
    assert not amount.mixed and amount.value == 3
    assert before == snapshot(session)


def test_nonshared_components_are_excluded_with_visible_counts(desktop):
    app, session, window = desktop, desktop.session, desktop._selection_window
    first, second, _ = app._selection_test_entities
    app.call(session.select, [first, second])
    excluded = {item.name: (item.present, item.total) for item in window.multi_model.excluded}
    assert excluded == {'Brain': (1, 2), 'Mover': (1, 2)}
    assert 'Brain' in window.selection_note.text() and 'Mover' in window.selection_note.text()
    assert '1' in window.selection_note.text() and '2' in window.selection_note.text()
    assert not any(field.component in excluded for field in window.multi_model.fields)
    before = snapshot(session)
    window.components.setCurrentText('Brain')
    window.reset_component()
    assert app.last_error and before == snapshot(session)


def test_ordered_selection_and_values_remain_stable_across_refreshes(desktop):
    app, session, window = desktop, desktop.session, desktop._selection_window
    first, second, _ = app._selection_test_entities
    before = snapshot(session)
    app.call(session.select, [second, first, second])
    assert session.selection == [second, first] and session.primary == first
    assert window.multi_model.entities == (second, first)
    assert field_for(window, 'MultiSelectionProbe', 'amount').values == (9, 3)
    labels = [window.multi_fields.item(index, 0).text() for index in range(window.multi_fields.rowCount())]
    for _ in range(3):
        app.refresh()
    assert window.multi_model.entities == (second, first)
    assert labels == [window.multi_fields.item(index, 0).text() for index in range(window.multi_fields.rowCount())]
    assert before == snapshot(session)


def test_multi_field_search_filters_presentation_only(desktop):
    app, session, window = desktop, desktop.session, desktop._selection_window
    first, second, _ = app._selection_test_entities
    app.call(session.select, [first, second])
    before = snapshot(session)
    count = window.multi_fields.rowCount()
    window.field_search.setText('eNeRgY value')
    visible = [window.multi_fields.item(index, 0).text() for index in range(count)
               if not window.multi_fields.isRowHidden(index)]
    assert visible == ['Energy.value']
    assert window.multi_fields.rowCount() == count and session.selection == [first, second]
    assert window.search.text() == '' and before == snapshot(session)
    window.field_search.clear()
    assert all(not window.multi_fields.isRowHidden(index) for index in range(count))
    assert before == snapshot(session)


def test_primary_pending_draft_is_retained_without_becoming_multi_target_edit(desktop):
    app, session, window = desktop, desktop.session, desktop._selection_window
    first, second, _ = app._selection_test_entities
    old = window.form.rows[f'entity.{first}.Position.x']
    old.input.setText('8.25')
    assert old.pending
    before = snapshot(session)
    app.call(session.select, [first, second])
    assert not window.form.rows and app.drafts[old.key] is old and not old.isVisible()
    assert old.input.text() == '8.25' and old.getter() == 2
    app.call(session.select, [second, first])
    assert not window.form.rows and app.drafts[old.key] is old
    app.call(session.select, second)
    second_row = window.form.rows[f'entity.{second}.Position.x']
    assert second_row is not old and second_row.input.text() == '4'
    assert old.input.text() == '8.25' and old.getter() == 2
    app.call(session.select, first)
    assert window.form.rows[old.key] is old and old.pending and not old.stale
    assert old.input.text() == '8.25' and not window.multi_fields.isVisible()
    assert before == snapshot(session)


def test_detached_shared_values_and_defaults_do_not_alias_world_or_registry(desktop):
    app, session, window = desktop, desktop.session, desktop._selection_window
    first, second, _ = app._selection_test_entities
    app.call(session.select, [first, second])
    before = snapshot(session)
    labels = field_for(window, 'MultiSelectionProbe', 'labels')
    labels.values[0].append('local only')
    labels.info.default.append('local default')
    assert session.world.get(first, 'MultiSelectionProbe').labels == ['same']
    assert session.world.get(second, 'MultiSelectionProbe').labels == ['same']
    info = next(field for field in COMPONENTS.get('MultiSelectionProbe').fields if field.name == 'labels')
    assert info.default == [] and before == snapshot(session)
    app.refresh()
    assert field_for(window, 'MultiSelectionProbe', 'labels').values == (['same'], ['same'])


def test_empty_selection_hides_both_single_and_shared_fields(desktop):
    app, session, window = desktop, desktop.session, desktop._selection_window
    first, second, _ = app._selection_test_entities
    app.call(session.select, [first, second])
    before = snapshot(session)
    app.call(session.clear_selection)
    assert not window.form.rows and not window.multi_fields.isVisible()
    assert not window.add_button.isEnabled() and not window.remove_button.isEnabled()
    assert before == snapshot(session)
