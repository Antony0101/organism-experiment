"""Registered defaults reset instance data without invoking default factories."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import pytest
pytest.importorskip('PySide6')

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest

from simworld import Position, World
from simworld.components import Parent
from simworld.registry import COMPONENTS, component, prop
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    calls = []

    def default_trail():
        calls.append('trail')
        return [1, 2]

    def default_config():
        calls.append('config')
        return {'items': [3, 4]}

    @component(name='InspectorResetProbe', category='tests')
    class InspectorResetProbe:
        required: int
        ratio: float = prop(.25, min=0, max=1)
        trail: list = prop(default_factory=default_trail)
        config: dict = prop(default_factory=default_config)
        locked: int = prop(3, widget='readonly')
        runtime: object = prop(None, init=False, serialize=False)

    @component(name='InspectorRequiredOnly', category='tests')
    class InspectorRequiredOnly:
        required: int

    world = World(12, 10, seed=7)
    parent = world.spawn(Position(1, 1), name='parent')
    first = world.spawn(Position(2, 3), Parent(parent),
                        InspectorResetProbe(99, .8, [8, 9], {'items': [7]}, 17),
                        InspectorRequiredOnly(5), name='first')
    second = world.spawn(Position(4, 5), InspectorResetProbe(77, .9, [10], {'items': [8]}, 19), name='second')
    world.get(first, 'InspectorResetProbe').runtime = {'keep': True}
    calls.clear()
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app._reset_entities, app._reset_parent, app._reset_calls = (first, second), parent, calls
    app.session.select(first)
    app.main.show()
    app._reset_window = app.open_window('Entities')
    app._reset_window.activateWindow()
    QTest.qWait(30)
    app.qt.processEvents()
    yield app
    app.shutdown()
    for name in ('InspectorResetProbe', 'InspectorRequiredOnly'):
        COMPONENTS._items.pop(name, None)


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world), session.history.token,
            deepcopy(session.world.resources['rng'].bit_generator.state), tuple(session.selection), session.dirty)


def row_for(app, field, component='InspectorResetProbe'):
    return app._reset_window.form.rows[f'entity.{app.session.primary}.{component}.{field}']


@pytest.mark.parametrize('field,expected', [('ratio', .25), ('trail', [1, 2]), ('config', {'items': [3, 4]})])
def test_field_reset_uses_detached_registered_default_and_one_exact_undo_redo(desktop, field, expected):
    app, session = desktop, desktop.session
    first = app._reset_entities[0]
    instance = session.world.get(first, 'InspectorResetProbe')
    before = snapshot(session)
    row = row_for(app, field)
    assert row.reset_button.isVisible() and row.reset_button.isEnabled()
    QTest.mouseClick(row.reset_button, Qt.MouseButton.LeftButton)
    assert not app.last_error and getattr(instance, field) == expected
    assert session.world.get(first, 'InspectorResetProbe') is instance
    assert len(session.history) == 1 and not app._reset_calls
    assert not row.pending and not row.error.text()
    app.call(session.undo)
    assert before == snapshot(session) and not app._reset_calls
    app.call(session.redo)
    assert getattr(instance, field) == expected and not app._reset_calls


def test_mutable_defaults_remain_independent_across_instances_and_registry(desktop):
    app, session = desktop, desktop.session
    first, second = app._reset_entities
    for entity in (first, second):
        app.call(session.select, entity)
        row_for(app, 'trail').reset_default()
        row_for(app, 'config').reset_default()
    one = session.world.get(first, 'InspectorResetProbe')
    two = session.world.get(second, 'InspectorResetProbe')
    assert one.trail == two.trail == [1, 2] and one.trail is not two.trail
    assert one.config == two.config == {'items': [3, 4]}
    assert one.config is not two.config and one.config['items'] is not two.config['items']
    one.trail.append(20)
    one.config['items'].append(21)
    assert two.trail == [1, 2] and two.config == {'items': [3, 4]}
    metadata = {field.name: field for field in COMPONENTS.get('InspectorResetProbe').fields}
    assert metadata['trail'].default == [1, 2] and metadata['config'].default == {'items': [3, 4]}
    assert not app._reset_calls


def test_component_reset_changes_supported_fields_and_explains_unsupported_ones(desktop):
    app, session, window = desktop, desktop.session, desktop._reset_window
    first = app._reset_entities[0]
    instance = session.world.get(first, 'InspectorResetProbe')
    runtime = instance.runtime
    before = snapshot(session)
    window.components.setCurrentText('InspectorResetProbe')
    assert window.reset_component_button.isEnabled()
    assert 'required' in window.reset_note.text().casefold()
    assert 'locked' in window.reset_note.text().casefold() and 'read' in window.reset_note.text().casefold()
    QTest.mouseClick(window.reset_component_button, Qt.MouseButton.LeftButton)
    assert not app.last_error
    assert (instance.ratio, instance.trail, instance.config) == (.25, [1, 2], {'items': [3, 4]})
    assert instance.required == 99 and instance.locked == 17 and instance.runtime is runtime
    assert runtime == {'keep': True} and len(session.history) == 1 and not app._reset_calls
    app.call(session.undo)
    assert before == snapshot(session) and instance.runtime is runtime
    app.call(session.redo)
    assert instance.trail == [1, 2] and not app._reset_calls


@pytest.mark.parametrize('field', ['required', 'locked'])
def test_required_and_readonly_fields_show_unavailable_reason_and_cannot_reset(desktop, field):
    app, session = desktop, desktop.session
    row = row_for(app, field)
    before = snapshot(session)
    assert not row.reset_button.isEnabled() and row.reset_button.toolTip().strip()
    row.reset_default()
    assert app.last_error and before == snapshot(session) and not app._reset_calls


def test_component_without_supported_defaults_disables_reset_with_reason(desktop):
    app, session, window = desktop, desktop.session, desktop._reset_window
    before = snapshot(session)
    window.components.setCurrentText('InspectorRequiredOnly')
    assert not window.reset_component_button.isEnabled()
    assert 'required' in (window.reset_note.text() + window.reset_component_button.toolTip()).casefold()
    assert before == snapshot(session)


def test_pending_field_blocks_reset_without_discarding_text_or_changing_model(desktop):
    app, session = desktop, desktop.session
    row = row_for(app, 'ratio')
    row.input.setText('.7')
    before = snapshot(session)
    assert row.pending and not row.reset_button.isEnabled()
    assert any(word in row.reset_button.toolTip().casefold() for word in ('draft', 'apply', 'discard'))
    row.reset_default()
    assert app.last_error and row.input.text() == '.7' and row.pending
    assert before == snapshot(session)


def test_pending_component_draft_blocks_whole_reset_but_unrelated_draft_does_not(desktop):
    app, session, window = desktop, desktop.session, desktop._reset_window
    ratio = row_for(app, 'ratio')
    ratio.input.setText('.7')
    window.components.setCurrentText('InspectorResetProbe')
    before = snapshot(session)
    window.reset_component()
    assert app.last_error and 'draft' in app.last_error.casefold()
    assert ratio.input.text() == '.7' and ratio.pending and before == snapshot(session)
    ratio.discard()
    position = row_for(app, 'x', 'Position')
    position.input.setText('9')
    window.reset_component()
    assert not app.last_error and position.input.text() == '9' and position.pending
    assert session.world.get(session.primary, Position).x == 2
    assert session.world.get(session.primary, 'InspectorResetProbe').ratio == .25
    assert len(session.history) == 1


def test_parent_default_reset_unparents_through_existing_entity_command(desktop):
    app, session = desktop, desktop.session
    first = app._reset_entities[0]
    before = snapshot(session)
    row = row_for(app, 'entity', 'Parent')
    assert row.reset_button.isEnabled()
    QTest.mouseClick(row.reset_button, Qt.MouseButton.LeftButton)
    assert not app.last_error and not session.world.has(first, Parent)
    assert len(session.history) == 1
    app.call(session.undo)
    assert before == snapshot(session) and session.world.get(first, Parent).entity == app._reset_parent


def test_preview_disables_field_and_component_resets(desktop):
    app, session, window = desktop, desktop.session, desktop._reset_window
    window.components.setCurrentText('InspectorResetProbe')
    app.call(session.play)
    before = snapshot(session)
    row = row_for(app, 'ratio')
    assert not row.reset_button.isEnabled() and not window.reset_component_button.isEnabled()
    row.reset_default()
    assert app.last_error and before == snapshot(session)
    window.reset_component()
    assert app.last_error and before == snapshot(session)
