"""Entities organizes instance values without mixing in type definitions."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import pytest
pytest.importorskip('PySide6')

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest

from simworld import Appearance, Brain, Position, World
from simworld.components import Parent
from simworld.modules.metabolism import Energy
from simworld.modules.movement import Mover
from simworld.registry import COMPONENTS, component
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    @component(name='OrganizedInspectorProbe', category='aaa')
    class OrganizedInspectorProbe:
        signal: float = 1.0
        note: str = 'type default'

    world = World(12, 10, seed=7)
    parent = world.spawn(Position(1, 1), name='Parent marker')
    entity = world.spawn(OrganizedInspectorProbe(17.25, 'live instance'), Energy(7.5, 80),
                         Brain('random_walk', {'step': 2}), Mover(2.5, .2),
                         Parent(parent), Appearance((20, 40, 60), 3), Position(2.75, 4.5), name='Mira')
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app.session.select(entity)
    app._organized_entity, app._organized_parent = entity, parent
    app.main.show()
    app._organized_window = app.open_window('Entities')
    app._organized_window.activateWindow()
    QTest.qWait(30)
    app.qt.processEvents()
    yield app
    app.shutdown()
    COMPONENTS._items.pop('OrganizedInspectorProbe', None)


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world), session.history.token,
            deepcopy(session.world.resources['rng'].bit_generator.state), tuple(session.selection), session.dirty)


def visible_rows(window):
    return {key for key, row in window.form.rows.items() if row.isVisible()}


def key(app, component, field):
    return f'entity.{app._organized_entity}.{component}.{field}'


def test_identity_common_fields_and_component_sections_lead_instance_editing(desktop):
    app, window = desktop, desktop._organized_window
    assert 'Instance values' in window.identity.text()
    assert 'Mira' in window.identity.text() and str(app._organized_entity) in window.identity.text()
    assert 'Selected full IDs' in window.identity.text()
    components = list(dict.fromkeys(row_key.split('.')[2] for row_key in window.form.rows))
    assert components[:5] == ['Position', 'Appearance', 'Brain', 'Energy', 'Mover']
    assert list(window.form.rows)[:2] == [key(app, 'Position', 'x'), key(app, 'Position', 'y')]
    assert list(window.form.group_headers) == components
    assert all(header.isVisible() for header in window.form.group_headers.values())
    assert window.form.rows[key(app, 'Energy', 'value')].input.text() == '7.5'
    assert window.form.rows[key(app, 'OrganizedInspectorProbe', 'signal')].input.text() == '17.25'


@pytest.mark.parametrize('query,expected', [
    ('pOsItIoN', {('Position', 'x'), ('Position', 'y')}),
    ('ENERGY value', {('Energy', 'value')}),
    ('OrganizedInspectorProbe note', {('OrganizedInspectorProbe', 'note')}),
    ('missing field', set()),
])
def test_component_field_search_changes_presentation_without_binding_or_selection_changes(desktop, query, expected):
    app, window = desktop, desktop._organized_window
    before, rows = snapshot(app.session), dict(window.form.rows)
    tree_ids = [window.tree.topLevelItem(index).data(0, Qt.ItemDataRole.UserRole)
                for index in range(window.tree.topLevelItemCount())]
    window.field_search.setFocus()
    window.field_search.setText(query)
    app.qt.processEvents()
    assert visible_rows(window) == {key(app, component, field) for component, field in expected}
    assert rows.keys() == window.form.rows.keys()
    assert all(window.form.rows[row_key] is row for row_key, row in rows.items())
    assert tree_ids == [window.tree.topLevelItem(index).data(0, Qt.ItemDataRole.UserRole)
                        for index in range(window.tree.topLevelItemCount())]
    assert window.search.text() == '' and window.field_search.objectName() == 'entity_field_search'
    assert before == snapshot(app.session)
    window.field_search.clear()
    assert visible_rows(window) == set(rows)
    assert before == snapshot(app.session)


def test_field_search_and_existing_entity_search_are_independent(desktop):
    app, window = desktop, desktop._organized_window
    before = snapshot(app.session)
    window.search.setText('Mira')
    assert window.tree.topLevelItemCount() == 2  # Matching Mira retains Parent marker as context.
    window.field_search.setText('Appearance size')
    assert visible_rows(window) == {key(app, 'Appearance', 'size')}
    assert window.tree.topLevelItemCount() == 2 and window.search.text() == 'Mira'
    assert app.session.selection == [app._organized_entity] and before == snapshot(app.session)
    window.field_search.clear()
    window.search.clear()
    assert window.tree.topLevelItemCount() == 2 and before == snapshot(app.session)


@pytest.mark.parametrize('pending', [False, True])
def test_refresh_preserves_focused_input_caret_and_text_selection(desktop, pending):
    app, window = desktop, desktop._organized_window
    row = window.form.rows[key(app, 'Position', 'x')]
    window.form.ensureWidgetVisible(row)
    row.input.setFocus()
    if pending:
        row.input.setText('8.125')
    row.input.setSelection(1, 3)
    app.qt.processEvents()
    text, selected, start, cursor = row.input.text(), row.input.selectedText(), row.input.selectionStart(), row.input.cursorPosition()
    before = snapshot(app.session)
    for _ in range(3):
        app.refresh()
        app.qt.processEvents()
    assert app.qt.focusWidget() is row.input
    assert row.input.text() == text and row.input.selectedText() == selected
    assert row.input.selectionStart() == start and row.input.cursorPosition() == cursor
    assert window.form.rows[row.key] is row and row.pending is pending
    assert before == snapshot(app.session)


def test_filter_keeps_focused_nonmatching_input_and_its_component_header_visible(desktop):
    app, window = desktop, desktop._organized_window
    row = window.form.rows[key(app, 'Position', 'x')]
    row.input.setFocus()
    app.qt.processEvents()
    before = snapshot(app.session)
    window.field_search.setText('Energy value')
    app.qt.processEvents()
    assert app.qt.focusWidget() is row.input and row.isVisible()
    assert window.form.group_headers['Position'].isVisible()
    assert key(app, 'Energy', 'value') in visible_rows(window)
    assert before == snapshot(app.session)


def test_hidden_pending_draft_survives_filter_clear_without_touching_model(desktop):
    app, window = desktop, desktop._organized_window
    row = window.form.rows[key(app, 'Position', 'x')]
    row.input.setText('9.875')
    assert row.pending and app.drafts[row.key] is row
    window.field_search.setFocus()
    window.field_search.setText('Energy value')
    before = snapshot(app.session)
    assert not row.isVisible()
    app.refresh()
    window.field_search.clear()
    assert window.form.rows[row.key] is row and row.isVisible()
    assert row.input.text() == '9.875' and row.pending and not row.stale
    assert app.session.world.get(app._organized_entity, Position).x == 2.75
    assert before == snapshot(app.session)


def test_surviving_row_and_pending_focus_survive_unrelated_component_addition(desktop):
    app, window = desktop, desktop._organized_window
    row = window.form.rows[key(app, 'Position', 'x')]
    row.input.setText('9.875')
    row.input.setFocus()
    row.input.setSelection(1, 3)
    app.qt.processEvents()
    selected, cursor = row.input.selectedText(), row.input.cursorPosition()
    app.call(app.session.add_component, app._organized_entity, 'Metabolism', {})
    assert not app.last_error
    app.qt.processEvents()
    assert window.form.rows[row.key] is row and row.pending and not row.stale
    assert app.qt.focusWidget() is row.input and row.input.selectedText() == selected
    assert row.input.cursorPosition() == cursor
    assert key(app, 'Metabolism', 'basal') in window.form.rows
    assert app.session.world.get(app._organized_entity, Position).x == 2.75
    assert len(app.session.history) == 1


@pytest.mark.parametrize('name,default_text,instance_value', [
    ('Energy', 'value: float; default=50.0', '7.5'),
    ('OrganizedInspectorProbe', 'signal: float; default=1.0', '17.25'),
])
def test_open_type_action_reuses_components_window_without_confusing_instance_values(desktop, name, default_text, instance_value):
    app, window = desktop, desktop._organized_window
    existing = app.open_window('Components')
    app.open_window('Entities')
    window.components.setCurrentText(name)
    assert window.open_type_button.isEnabled()
    before = snapshot(app.session)
    QTest.mouseClick(window.open_type_button, Qt.MouseButton.LeftButton)
    assert app.windows['Components'] is existing and existing.isVisible() and existing.chosen == name
    assert default_text in existing.details.toPlainText()
    assert 'type definition, not one instance' in existing.details.toPlainText()
    field = 'value' if name == 'Energy' else 'signal'
    assert window.form.rows[key(app, name, field)].input.text() == instance_value
    app.refresh()
    assert existing.chosen == name and before == snapshot(app.session)


def test_empty_selection_has_no_instance_fields_or_open_type_target(desktop):
    app, window = desktop, desktop._organized_window
    app.call(app.session.clear_selection)
    assert not window.form.rows and not window.form.group_headers
    assert not window.open_type_button.isEnabled()
    assert '(none)' in window.identity.text()
