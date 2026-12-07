"""Component clipboard review protects target identity and reference intent."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import json
from types import SimpleNamespace
import pytest
pytest.importorskip('PySide6')

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from simworld import Position, World
from simworld.components import Parent
from simworld.registry import COMPONENTS, component, prop
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.component_clipboard import copy_component_data
from simworld.editor.gui_component_clipboard import ComponentPasteDialog, clipboard_document_id
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.desktop import DesktopController


@pytest.fixture
def desktop(tmp_path):
    calls = []

    def payload_default():
        calls.append('factory')
        return {}

    @component(name='ClipboardProbe', category='tests')
    class ClipboardProbe:
        amount: int = prop(2, min=0, max=10)
        payload: dict = prop(default_factory=payload_default)
        explicit_ref: int = prop(0, widget='entity')
        inferred_ref: 'Entity' = 0
        locked: str = prop('fixed', widget='readonly')
        cache: dict = prop(default_factory=dict, serialize=False)

    @component(name='ClipboardMarker', category='tests')
    class ClipboardMarker:
        pass

    world = World(12, 10, seed=7)
    ancestor = world.spawn(Position(1, 1), name='ancestor')
    source = world.spawn(Position(2, 3), Parent(ancestor),
                         ClipboardProbe(7, {'nested': [1, 2]}, ancestor, ancestor, 'source lock', {'source': 1}),
                         ClipboardMarker(), name='source')
    target = world.spawn(Position(4, 3), Parent(ancestor),
                         ClipboardProbe(3, {'target': [9]}, source, source, 'target lock', {'target': 2}),
                         ClipboardMarker(), name='target')
    child = world.spawn(Position(6, 3), Parent(target), name='child')
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app._clipboard_ids = ancestor, source, target, child
    app._clipboard_class, app._clipboard_calls = ClipboardProbe, calls
    app.session.select(target)
    app.main.show()
    app._clipboard_window = app.open_window('Entities')
    app._clipboard_window.components.setCurrentText('ClipboardProbe')
    app.qt.processEvents()
    calls.clear()
    yield app
    app.shutdown()
    COMPONENTS._items.pop('ClipboardProbe', None)
    COMPONENTS._items.pop('ClipboardMarker', None)


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world), session.history.token,
            deepcopy(session.world.resources['rng'].bit_generator.state), tuple(session.selection), session.dirty)


def source_text(app, component='ClipboardProbe'):
    return copy_component_data(app.session.world, app._clipboard_ids[1], component,
                               clipboard_document_id(app))


def dialog(app, text=None, component='ClipboardProbe'):
    window = ComponentPasteDialog(app, app._clipboard_ids[2], component,
                                  source_text(app, component) if text is None else text)
    window.show()
    app.qt.processEvents()
    return window


def test_copy_uses_system_clipboard_and_excludes_runtime_and_readonly_values(desktop):
    app, session, entities = desktop, desktop.session, desktop._clipboard_window
    app.call(session.select, app._clipboard_ids[1])
    before = snapshot(session)
    QTest.mouseClick(entities.copy_component_button, Qt.MouseButton.LeftButton)
    assert not app.last_error
    payload = json.loads(app.qt.clipboard().text())
    assert payload['format'] == 'simworld-component' and payload['version'] == 1
    assert payload['component'] == 'ClipboardProbe'
    assert payload['fields'] == {'amount': 7, 'payload': {'nested': [1, 2]},
                                 'explicit_ref': app._clipboard_ids[0], 'inferred_ref': app._clipboard_ids[0]}
    assert payload['source_document_id'] == clipboard_document_id(app)
    assert before == snapshot(session) and app._clipboard_calls == []


def test_different_desktop_controllers_have_distinct_document_tokens_at_same_epoch(desktop):
    other = DesktopController(desktop.session)
    try:
        assert desktop.controller.epoch == other.epoch == 0
        assert desktop.controller.document_token != other.document_token
        first = clipboard_document_id(desktop)
        second = clipboard_document_id(SimpleNamespace(session=desktop.session, controller=other))
        assert first != second
        assert first == f'{desktop.controller.document_token}:0'
        assert second == f'{other.document_token}:0'
    finally:
        other.close()


def test_marker_component_copies_and_pastes_empty_fields_as_noop(desktop):
    app, session, entities = desktop, desktop.session, desktop._clipboard_window
    entities.components.setCurrentText('ClipboardMarker')
    before = snapshot(session)
    entities.copy_component()
    text = app.qt.clipboard().text()
    assert json.loads(text)['fields'] == {}
    window = dialog(app, text, 'ClipboardMarker')
    assert window.apply_button.isEnabled()
    window.apply_changes()
    assert window.result() == QDialog.DialogCode.Accepted and not app.last_error
    assert before == snapshot(session) and not len(session.history)


def test_paste_review_is_readonly_defaults_to_clear_and_cancel_is_neutral(desktop):
    before = snapshot(desktop.session)
    window = dialog(desktop)
    assert window.preview.isReadOnly()
    assert json.loads(window.preview.toPlainText()) == json.loads(source_text(desktop))
    assert window.reference_policy.currentData() == 'clear'
    assert window.apply_button.isEnabled() and not window.error.text()
    window.reference_policy.setCurrentIndex(window.reference_policy.findData('preserve'))
    assert window.apply_button.isEnabled()
    QTest.mouseClick(window.cancel_button, Qt.MouseButton.LeftButton)
    assert window.result() == QDialog.DialogCode.Rejected
    assert before == snapshot(desktop.session) and desktop._clipboard_calls == []


def test_actual_paste_button_opens_modal_review_and_cancel_preserves_scene(desktop):
    app, entities = desktop, desktop._clipboard_window
    app.qt.clipboard().setText(source_text(app))
    before, seen = snapshot(app.session), []

    def cancel():
        seen.append(entities.paste_dialog)
        assert app._modal_depth == 1 and entities.paste_dialog.isVisible()
        entities.paste_dialog.cancel_button.click()

    QTimer.singleShot(0, cancel)
    QTest.mouseClick(entities.paste_component_button, Qt.MouseButton.LeftButton)
    assert seen and app._modal_depth == 0 and before == snapshot(app.session)


def test_paste_changes_existing_instance_once_with_exact_undo_and_independent_data(desktop):
    app, session = desktop, desktop.session
    source, target = (session.world.get(entity, 'ClipboardProbe') for entity in app._clipboard_ids[1:3])
    cache = target.cache
    before = snapshot(session)
    window = dialog(app)
    QTest.mouseClick(window.apply_button, Qt.MouseButton.LeftButton)
    assert window.result() == QDialog.DialogCode.Accepted and not app.last_error
    assert len(session.history) == 1 and session.world.get(app._clipboard_ids[2], 'ClipboardProbe') is target
    assert target.amount == 7 and target.payload == source.payload == {'nested': [1, 2]}
    assert target.payload is not source.payload and target.payload['nested'] is not source.payload['nested']
    assert target.explicit_ref == target.inferred_ref == 0
    assert target.locked == 'target lock' and target.cache is cache and cache == {'target': 2}
    after = snapshot(session)
    app.call(session.undo)
    assert not app.last_error and before == snapshot(session)
    app.call(session.redo)
    assert not app.last_error and after == snapshot(session) and app._clipboard_calls == []
    target.payload['nested'].append(3)
    assert source.payload == {'nested': [1, 2]}


@pytest.mark.parametrize('invalid', ['json', 'version', 'component', 'unknown', 'readonly', 'runtime',
                                   'bounds', 'dictionary', 'reference_float', 'nonfinite', 'duplicate'])
def test_invalid_payload_is_visible_disabled_and_never_changes_scene_or_redo(desktop, invalid):
    app, session = desktop, desktop.session
    session.set_field(app._clipboard_ids[2], 'ClipboardProbe', 'amount', 4)
    session.undo()
    payload = json.loads(source_text(app))
    if invalid == 'json':
        text = '{not json'
    elif invalid == 'duplicate':
        text = source_text(app).replace('"version": 1', '"version": 1, "version": 1')
    else:
        if invalid == 'version':
            payload['version'] = 2
        elif invalid == 'component':
            payload['component'] = 'Position'
        elif invalid in ('unknown', 'readonly', 'runtime'):
            payload['fields'][{'unknown': 'missing', 'readonly': 'locked', 'runtime': 'cache'}[invalid]] = 2
        elif invalid == 'bounds':
            payload['fields']['amount'] = 11
        elif invalid == 'dictionary':
            payload['fields']['payload'] = []
        elif invalid == 'reference_float':
            payload['fields']['explicit_ref'] = float(app._clipboard_ids[0])
        else:
            payload['fields']['amount'] = float('inf')
        text = json.dumps(payload)
    before = snapshot(session)
    window = dialog(app, text)
    assert window.error.text() and not window.apply_button.isEnabled()
    assert window.preview.toPlainText()
    window.apply_changes()
    assert window.error.text() and window.isVisible() and before == snapshot(session)
    assert session.history.can_redo and app._clipboard_calls == []
    window.reject()


@pytest.mark.parametrize('stale', ['base', 'instance', 'missing_component', 'dead_entity', 'class', 'world', 'epoch'])
def test_changed_target_or_document_rejects_without_editing_anything(desktop, monkeypatch, stale):
    app, session = desktop, desktop.session
    target = app._clipboard_ids[2]
    window = dialog(app)
    if stale == 'base':
        session.world.get(target, 'ClipboardProbe').payload['target'].append(10)
    elif stale == 'instance':
        session.world.add(target, app._clipboard_class(3, {'target': [9]}, app._clipboard_ids[1], app._clipboard_ids[1]))
    elif stale == 'missing_component':
        session.world.remove(target, 'ClipboardProbe')
    elif stale == 'dead_entity':
        session.world.despawn(target)
    elif stale == 'class':
        monkeypatch.setattr(COMPONENTS.get('ClipboardProbe'), 'cls', type('ReplacementClipboardProbe', (), {}))
    elif stale == 'world':
        app.call(session.new_scene, 5, 4)
    else:
        monkeypatch.setattr(app.controller, 'epoch', app.controller.epoch + 1)
    before = snapshot(session)
    window.apply_changes()
    assert window.error.text() and window.isVisible() and before == snapshot(session)
    window.reject()


def test_pending_component_draft_blocks_paste_without_overwriting_text(desktop):
    app, session = desktop, desktop.session
    target = app._clipboard_ids[2]
    row = app._clipboard_window.form.rows[f'entity.{target}.ClipboardProbe.amount']
    row.input.setText('6')
    window = dialog(app)
    before = snapshot(session)
    window.apply_changes()
    assert 'draft' in window.error.text().casefold() and window.isVisible()
    assert row.pending and row.input.text() == '6' and before == snapshot(session)
    window.reject()


def test_preserve_references_requires_explicit_choice_and_same_document(desktop):
    app, session = desktop, desktop.session
    window = dialog(app)
    window.reference_policy.setCurrentIndex(window.reference_policy.findData('preserve'))
    window.apply_changes()
    assert window.result() == QDialog.DialogCode.Accepted and not app.last_error
    target = session.world.get(app._clipboard_ids[2], 'ClipboardProbe')
    assert target.explicit_ref == target.inferred_ref == app._clipboard_ids[0]


def test_same_numeric_ids_in_foreign_document_do_not_authorize_preservation(desktop):
    app, session = desktop, desktop.session
    foreign = World(12, 10, seed=99)
    assert foreign.spawn(Position()) == app._clipboard_ids[0]
    payload = json.loads(source_text(app))
    payload['source_document_id'] = f'{id(foreign)}:0'
    before = snapshot(session)
    window = dialog(app, json.dumps(payload))
    assert window.apply_button.isEnabled()  # Clearing foreign references is intentional and safe.
    window.reference_policy.setCurrentIndex(window.reference_policy.findData('preserve'))
    assert not window.apply_button.isEnabled() and 'document' in window.error.text().casefold()
    window.apply_changes()
    assert window.isVisible() and before == snapshot(session)
    window.reject()


def test_dead_preserved_reference_rejects_but_clear_policy_remains_available(desktop):
    app, session = desktop, desktop.session
    window = dialog(app)
    session.world.despawn(app._clipboard_ids[0])
    before = snapshot(session)
    window.reference_policy.setCurrentIndex(window.reference_policy.findData('preserve'))
    assert not window.apply_button.isEnabled() and 'alive' in window.error.text().casefold()
    assert before == snapshot(session)
    window.reference_policy.setCurrentIndex(window.reference_policy.findData('clear'))
    assert window.apply_button.isEnabled() and not window.error.text()
    window.reject()


def test_parent_default_clear_unparents_with_exact_undo(desktop):
    app, session = desktop, desktop.session
    before = snapshot(session)
    window = dialog(app, component='Parent')
    window.apply_changes()
    assert window.result() == QDialog.DialogCode.Accepted and not app.last_error
    assert 'Parent' not in session.world.components_of(app._clipboard_ids[2]) and len(session.history) == 1
    app.call(session.undo)
    assert not app.last_error and before == snapshot(session)


def test_preserving_parent_reference_that_creates_cycle_is_disabled_and_atomic(desktop):
    app, session = desktop, desktop.session
    payload = json.loads(source_text(app, 'Parent'))
    payload['fields']['entity'] = app._clipboard_ids[3]
    before = snapshot(session)
    window = dialog(app, json.dumps(payload), 'Parent')
    window.reference_policy.setCurrentIndex(window.reference_policy.findData('preserve'))
    assert not window.apply_button.isEnabled() and 'cycle' in window.error.text().casefold()
    window.apply_changes()
    assert window.isVisible() and before == snapshot(session)
    window.reject()


def test_preview_allows_copy_but_blocks_paste_and_already_open_dialog(desktop):
    app, session, entities = desktop, desktop.session, desktop._clipboard_window
    window = dialog(app)
    app.call(session.play)
    assert entities.copy_component_button.isEnabled() and not entities.paste_component_button.isEnabled()
    before = snapshot(session)
    entities.copy_component()
    assert not app.last_error and json.loads(app.qt.clipboard().text())['component'] == 'ClipboardProbe'
    window.apply_changes()
    assert window.error.text() and window.isVisible() and before == snapshot(session)
    window.reject()
