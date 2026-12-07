"""Field constraints and errors remain beside intact, uncommitted inputs."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import pytest
pytest.importorskip('PySide6')

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest

from simworld import Position, World
from simworld.registry import COMPONENTS, component, prop
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    @component(name='InlineValidationProbe', category='tests')
    class InlineValidationProbe:
        whole: int = prop(3, min=1, max=9, tooltip='A whole-number budget.')
        ratio: float = prop(.5, min=0, max=1, tooltip='A fraction between zero and one.')
        enabled: bool = True
        title: str = prop('calm', tooltip='Free-form display text.')
        tags: list = prop(default_factory=list)
        options: dict = prop(default_factory=dict)
        state: str = prop('calm', choices=['calm', 'busy'], tooltip='Choose the current state.')
        color: tuple = prop((10, 20, 30), widget='color')
        locked: str = prop('fixed', widget='readonly', tooltip='Calculated elsewhere.')
        runtime: object = prop(None, init=False, serialize=False)

    world = World(12, 10, seed=7)
    entity = world.spawn(Position(2, 3), InlineValidationProbe(), name='Editable')
    world.resources['config'] = {'count': 2}
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app.session.select(entity)
    app._validation_entity = entity
    app.main.show()
    app._validation_window = app.open_window('Entities')
    app._validation_window.activateWindow()
    QTest.qWait(30)
    app.qt.processEvents()
    yield app
    app.shutdown()
    COMPONENTS._items.pop('InlineValidationProbe', None)


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world), session.history.token,
            deepcopy(session.world.resources['rng'].bit_generator.state), tuple(session.selection), session.dirty)


def row_for(app, field):
    return app._validation_window.form.rows[f'entity.{app._validation_entity}.InlineValidationProbe.{field}']


def test_metadata_hints_describe_type_bounds_choices_and_tooltip(desktop):
    whole, ratio, state = (row_for(desktop, name) for name in ('whole', 'ratio', 'state'))
    assert whole.field_info is not None and whole.field_info.name == 'whole'
    assert all(token in whole.hint.text().casefold() for token in ('int', '1', '9', 'whole-number budget'))
    assert all(token in ratio.hint.text().casefold() for token in ('float', '0', '1', 'fraction'))
    assert all(token in state.hint.text().casefold() for token in ('calm', 'busy', 'current state'))
    assert whole.hint.isVisible() and ratio.hint.isVisible() and state.hint.isVisible()


@pytest.mark.parametrize('field,text', [
    ('whole', '0'), ('whole', '10'), ('whole', '3.5'), ('whole', 'true'),
    ('ratio', '-.1'), ('ratio', '1.1'), ('ratio', 'nan'), ('ratio', 'Infinity'), ('ratio', '1e309'),
    ('enabled', 'yes'), ('enabled', '1'),
    ('tags', '{}'), ('tags', '[1,'),
    ('options', '[]'), ('options', '{"x":'),
    ('state', 'happy'), ('color', '10, 256, 20'), ('color', '1, 2'),
])
def test_invalid_values_show_live_inline_error_and_apply_never_partially_mutates(desktop, field, text):
    app, session = desktop, desktop.session
    row = row_for(app, field)
    before = snapshot(session)
    row.input.setText(text)
    assert row.pending and row.error.text() and row.error.isVisible()
    assert row.input.text() == text and before == snapshot(session)
    assert row.apply.isEnabled()
    QTest.mouseClick(row.apply, Qt.MouseButton.LeftButton)
    assert app.last_error and row.error.text() and row.input.text() == text
    assert before == snapshot(session)


@pytest.mark.parametrize('field,text,expected', [
    ('whole', '8', 8), ('ratio', '.75', .75), ('enabled', 'false', False),
    ('tags', '[1, "two"]', [1, 'two']), ('options', '{"gain": 3}', {'gain': 3}),
    ('state', 'busy', 'busy'), ('title', '{"ordinary": "text"}', '{"ordinary": "text"}'),
])
def test_valid_correction_clears_error_before_committing_then_roundtrips_once(desktop, field, text, expected):
    app, session = desktop, desktop.session
    row = row_for(app, field)
    before = snapshot(session)
    invalid = 'not valid' if field not in ('title',) else None
    if invalid is not None:
        row.input.setText(invalid)
        assert row.error.text()
    row.input.setText(text)
    assert not row.error.text() and not row.error.isVisible()
    assert before == snapshot(session)
    QTest.mouseClick(row.apply, Qt.MouseButton.LeftButton)
    assert not app.last_error and not row.pending
    assert not row.error.text() and not row.error.isVisible()
    assert row.apply.text() == 'Apply'
    assert getattr(session.world.get(app._validation_entity, 'InlineValidationProbe'), field) == expected
    assert len(session.history) == 1
    app.call(session.undo)
    assert before == snapshot(session)
    app.call(session.redo)
    assert getattr(session.world.get(app._validation_entity, 'InlineValidationProbe'), field) == expected


def test_invalid_input_error_caret_and_draft_survive_refresh_and_reappear_after_filter(desktop):
    app, window = desktop, desktop._validation_window
    row = row_for(app, 'whole')
    window.form.ensureWidgetVisible(row)
    row.input.setFocus()
    row.input.setText('invalid integer')
    row.input.setSelection(1, 4)
    app.qt.processEvents()
    before = snapshot(app.session)
    error, selected, cursor = row.error.text(), row.input.selectedText(), row.input.cursorPosition()
    for _ in range(3):
        app.refresh()
        app.qt.processEvents()
    assert window.form.rows[row.key] is row and app.qt.focusWidget() is row.input
    assert row.error.text() == error and row.error.isVisible()
    assert row.input.text() == 'invalid integer' and row.input.selectedText() == selected
    assert row.input.cursorPosition() == cursor and before == snapshot(app.session)
    window.field_search.setFocus()
    window.field_search.setText('Position x')
    assert not row.isVisible()
    window.field_search.clear()
    assert row.isVisible() and row.error.text() == error and row.pending
    assert app.drafts[row.key] is row and before == snapshot(app.session)


def test_conflict_error_takes_precedence_over_parse_error_until_discard(desktop):
    app, session = desktop, desktop.session
    row = row_for(app, 'whole')
    before = snapshot(session)
    row.input.setText('bad integer')
    parse_error = row.error.text()
    assert parse_error
    app.call(session.set_field, app._validation_entity, 'InlineValidationProbe', 'whole', 5)
    assert row.stale and row.error.text() != parse_error
    assert 'changed' in row.error.text().casefold() and not row.apply.isEnabled()
    assert row.input.text() == 'bad integer'
    row.discard()
    assert row.input.text() == '5' and not row.pending and not row.error.text()
    app.call(session.undo)
    assert before == snapshot(session)


def test_readonly_and_nonserialized_runtime_fields_cannot_be_edited(desktop):
    app, session = desktop, desktop.session
    row = row_for(app, 'locked')
    assert row.readonly and row.input.isReadOnly() and not row.apply.isVisible()
    assert not any(name.endswith('.runtime') for name in app._validation_window.form.rows)
    before = snapshot(session)
    row.input.setFocus()
    QTest.keyClicks(row.input, 'changed')
    row.commit()
    assert row.input.text() == 'fixed' and before == snapshot(session)


def test_enter_uses_same_validation_without_discarding_invalid_text(desktop):
    app, session = desktop, desktop.session
    row = row_for(app, 'ratio')
    before = snapshot(session)
    row.input.setFocus()
    row.input.setText('2')
    QTest.keyClick(row.input, Qt.Key.Key_Return)
    assert app.last_error and row.input.text() == '2' and row.error.text()
    assert before == snapshot(session)
    row.input.setText('.25')
    assert not row.error.text()
    QTest.keyClick(row.input, Qt.Key.Key_Return)
    assert not app.last_error and session.world.get(app._validation_entity, 'InlineValidationProbe').ratio == .25
    assert len(session.history) == 1 and not row.error.text()


def test_world_resource_json_has_live_error_and_valid_explicit_correction(desktop):
    app, session = desktop, desktop.session
    window = app.open_window('World')
    row = window.form.rows['resource.config']
    before = snapshot(session)
    row.input.setText('{malformed')
    assert row.field_info is None and row.error.text() and row.error.isVisible()
    assert before == snapshot(session)
    app.refresh()
    assert row.input.text() == '{malformed' and row.error.text()
    row.input.setText('{"count": 4}')
    assert not row.error.text() and before == snapshot(session)
    QTest.mouseClick(row.apply, Qt.MouseButton.LeftButton)
    assert not app.last_error and session.world.resources['config'] == {'count': 4}
    assert len(session.history) == 1
    app.call(session.undo)
    assert before == snapshot(session)
