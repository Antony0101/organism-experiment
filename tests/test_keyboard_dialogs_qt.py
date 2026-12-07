"""Custom dialogs separate local Enter from incidental button defaults."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
from types import SimpleNamespace

import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QInputDialog,
                               QLineEdit, QMessageBox, QPushButton)

from simworld import Brain, Position, World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_brain_config import BrainConfigDialog
from simworld.editor.gui_entity_creator import EntityCreatorDialog
from simworld.editor.gui_multi_fields import MultiFieldDialog
from simworld.editor.gui_qt import DesktopApp, SchemaDraftDialog
from simworld.editor.gui_rule_actions import RuleActionsDialog
from simworld.editor.gui_rule_conditions import RuleConditionsDialog
from simworld.editor.gui_source_activation import SourceActivationDialog
from simworld.editor.gui_source_editor import SourceConflictDialog


RULE_PARAMS = {'rules': [{'when': 'x >= 0', 'do': {'action': 'move', 'dx': 1, 'dy': 0}}]}


@pytest.fixture
def desktop(tmp_path):
    world = World(12, 10, seed=91)
    first = world.spawn(Position(2, 3), Brain('rule', deepcopy(RULE_PARAMS)))
    second = world.spawn(Position(4, 5))
    session = EditorSession(world)
    session.select([first, second])
    app = DesktopApp(session, settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat),
                     recovery_root=tmp_path / 'recovery')
    app._keyboard_targets = first, second
    app.main.show()
    app.open_window('Entities')
    app.qt.processEvents()
    yield app
    app.shutdown()


def state(app):
    session = app.session
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.rng.bit_generator.state), session.history.token,
            tuple(session.selection), session.dirty, session.world.tick, session.mode)


def show(app, dialog, focus=None):
    dialog.show()
    dialog.activateWindow()
    if focus is not None:
        focus.setFocus()
    app.qt.processEvents()
    if focus is not None:
        assert focus.hasFocus()
    return dialog


def press_without_nested_dialog(app, dialog, widget, key):
    """A regression must fail rather than hang inside an accidental child exec."""
    unexpected = []
    guard = QTimer(dialog)
    guard.setSingleShot(True)
    def close_unexpected():
        modal = QApplication.activeModalWidget()
        if modal is not None and modal is not dialog:
            unexpected.append(modal)
            modal.reject()
    guard.timeout.connect(close_unexpected)
    guard.start(50)
    try:
        QTest.keyClick(widget, key)
    finally:
        guard.stop()
    app.qt.processEvents()
    assert not unexpected, 'Enter opened an unrelated child dialog'


@pytest.mark.parametrize('kind', ['schema', 'brain', 'actions', 'conditions'])
@pytest.mark.parametrize('key', [Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_enter_in_detached_input_does_not_activate_incidental_button(desktop, kind, key):
    app = desktop
    if kind == 'schema':
        dialog = SchemaDraftDialog(app, parent=app.main)
        widget = dialog.name
        widget.setText('DetachedKeyboardType')
        inspect = lambda: dialog.raw_snapshot()
    elif kind == 'brain':
        dialog = BrainConfigDialog(app, app._keyboard_targets[0])
        widget = dialog.controls['rules']
        inspect = lambda: (dialog.kind.currentText(), dialog.current_params())
    elif kind == 'actions':
        dialog = RuleActionsDialog(app, RULE_PARAMS)
        widget = dialog.controls['dx']
        inspect = lambda: (dialog.rules.count(), dialog.actions.count(), deepcopy(dialog.draft_params))
    else:
        dialog = RuleConditionsDialog(app, RULE_PARAMS)
        widget = dialog.conditions.cellWidget(0, 0).lineEdit()
        inspect = lambda: (dialog.conditions.rowCount(), deepcopy(dialog.draft_params))
    show(app, dialog, widget)
    assert not any(button.isDefault() or button.autoDefault()
                   for button in dialog.findChildren(QPushButton) if button.window() is dialog)
    before, detached = state(app), inspect()
    press_without_nested_dialog(app, dialog, widget, key)
    assert dialog.isVisible() and widget.hasFocus()
    assert state(app) == before and inspect() == detached
    assert not getattr(dialog, 'result_params', None)
    dialog.reject()


@pytest.mark.parametrize('key', [Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_multi_field_invalid_enter_retains_text_then_valid_enter_commits_once(desktop, key):
    app, session = desktop, desktop.session
    field = next(field for field in app.windows['Entities'].multi_model.fields
                 if field.component == 'Position' and field.name == 'x')
    dialog = show(app, MultiFieldDialog(app, field))
    dialog.input.setFocus()
    QTest.keyClicks(dialog.input, 'invalid number')
    before = state(app)
    QTest.keyClick(dialog.input, key)
    assert dialog.isVisible() and dialog.input.text() == 'invalid number'
    assert dialog.error.text() and state(app) == before and not len(session.history)
    dialog.input.selectAll()
    QTest.keyClicks(dialog.input, '6.5')
    QTest.keyClick(dialog.input, key)
    assert not dialog.isVisible() and dialog.result() == QDialog.DialogCode.Accepted
    assert not app.last_error and len(session.history) == 1
    assert [session.world.get(entity, 'Position').x for entity in app._keyboard_targets] == [6.5, 6.5]
    app.call(session.undo)
    assert state(app) == before


@pytest.mark.parametrize('key', [Qt.Key.Key_Return, Qt.Key.Key_Space])
def test_focused_custom_push_button_activates_once(desktop, key):
    dialog = SchemaDraftDialog(desktop, parent=desktop.main)
    button = next(button for button in dialog.findChildren(QPushButton) if button.text() == 'Add field')
    show(desktop, dialog, button)
    before = state(desktop)
    QTest.keyClick(button, key)
    assert dialog.fields.rowCount() == 1 and dialog.isVisible()
    assert state(desktop) == before and dialog.review_plan is None
    dialog.reject()


def test_button_added_after_show_has_no_incidental_enter_but_focused_enter_works(desktop):
    app = desktop
    dialog = show(app, SchemaDraftDialog(app, parent=app.main))
    calls = []
    button = QPushButton('Dynamically added action', dialog)
    button.clicked.connect(lambda: calls.append('clicked'))
    dialog.layout().addWidget(button)
    show(app, dialog, dialog.name)
    QTest.keyClicks(dialog.name, 'DynamicButtonType')
    before = state(app)
    QTest.keyClick(dialog.name, Qt.Key.Key_Return)
    assert calls == [] and dialog.isVisible() and dialog.fields.rowCount() == 0
    assert not button.isDefault() and not button.autoDefault() and state(app) == before
    button.setFocus()
    app.qt.processEvents()
    assert button.hasFocus()
    QTest.keyClick(button, Qt.Key.Key_Return)
    assert calls == ['clicked'] and dialog.isVisible() and state(app) == before
    dialog.reject()


def test_schema_table_delegate_return_commits_cell_without_running_dialog_action(desktop):
    app = desktop
    dialog = SchemaDraftDialog(app, parent=app.main)
    dialog.add_field()
    show(app, dialog, dialog.fields)
    dialog.fields.setCurrentCell(0, 0)
    dialog.fields.editItem(dialog.fields.item(0, 0))
    app.qt.processEvents()
    editor = app.qt.focusWidget()
    assert isinstance(editor, QLineEdit) and dialog.fields.isAncestorOf(editor)
    editor.selectAll()
    QTest.keyClicks(editor, 'renamed_field')
    before = state(app)
    QTest.keyClick(editor, Qt.Key.Key_Return)
    app.qt.processEvents()
    assert dialog.fields.item(0, 0).text() == 'renamed_field'
    assert dialog.fields.rowCount() == 1 and dialog.review_plan is None
    assert dialog.isVisible() and state(app) == before
    dialog.reject()


def test_creator_table_delegate_return_does_not_trigger_intentional_create_default(desktop):
    app = desktop
    dialog = EntityCreatorDialog(app)
    row = dialog.field_rows['Appearance', 'size']
    dialog.fields.item(row, 0).setCheckState(Qt.CheckState.Checked)
    show(app, dialog, dialog.fields)
    assert dialog.create_button.isDefault()
    item = dialog.fields.item(row, 3)
    dialog.fields.setCurrentCell(row, 3)
    dialog.fields.scrollToItem(item)
    dialog.fields.editItem(item)
    app.qt.processEvents()
    editor = app.qt.focusWidget()
    assert isinstance(editor, QLineEdit) and dialog.fields.isAncestorOf(editor)
    editor.selectAll()
    QTest.keyClicks(editor, '3')
    before = state(app)
    QTest.keyClick(editor, Qt.Key.Key_Return)
    app.qt.processEvents()
    assert dialog.fields.item(row, 3).text() == '3' and dialog.isVisible()
    assert dialog.created_entity is None and not len(app.session.history) and state(app) == before
    dialog.reject()


def test_entity_creator_retains_intentional_create_default(desktop):
    app = desktop
    dialog = EntityCreatorDialog(app)
    show(app, dialog, dialog.name)
    assert dialog.create_button.isDefault() and dialog.create_button.autoDefault()
    assert not dialog.cancel_button.isDefault() and not dialog.cancel_button.autoDefault()
    QTest.keyClicks(dialog.name, 'Created with Enter')
    count = app.session.world.count()
    QTest.keyClick(dialog.name, Qt.Key.Key_Return)
    assert dialog.result() == QDialog.DialogCode.Accepted and not dialog.isVisible()
    assert app.session.world.count() == count + 1 and len(app.session.history) == 1
    assert app.session.world.name_of(dialog.created_entity) == 'Created with Enter'


@pytest.mark.parametrize('kind', ['source_conflict', 'source_activation'])
def test_source_reviews_keep_cancel_as_intentional_default(desktop, tmp_path, kind):
    app = desktop
    if kind == 'source_conflict':
        status = SimpleNamespace(disk_digest='reviewed-hash', disk_text='pass\n', disk_error=None)
        dialog = SourceConflictDialog(SimpleNamespace(path=tmp_path / 'review.py'), status, app.main)
        text = dialog.disk_text
    else:
        plan = SimpleNamespace(plugin='plugin:review', path=tmp_path / 'review.py',
                               applied_digest='applied-hash', disk_digest='reviewed-hash',
                               disk_text='pass\n', is_loaded=True)
        dialog = SourceActivationDialog(app, plan)
        text = dialog.saved_text
    show(app, dialog, text)
    assert dialog.cancel_button.isDefault() and dialog.cancel_button.autoDefault()
    assert all(not button.isDefault() and not button.autoDefault()
               for button in dialog.findChildren(QPushButton) if button is not dialog.cancel_button)
    before = state(app)
    # Target the dialog itself to exercise its Return/default route. Return in
    # either read-only source text area retains the native text-widget behavior.
    QTest.keyClick(dialog, Qt.Key.Key_Return)
    assert not dialog.isVisible() and dialog.choice == 'cancel'
    assert state(app) == before


def test_builtin_input_dialog_keeps_native_ok_default_and_enter(desktop):
    app = desktop
    dialog = QInputDialog(app.main)
    dialog.setInputMode(QInputDialog.InputMode.TextInput)
    dialog.setLabelText('Native prompt value')
    dialog.setTextValue('')
    show(app, dialog)
    editor = dialog.findChild(QLineEdit)
    editor.setFocus()
    box = dialog.findChild(QDialogButtonBox)
    assert box.button(QDialogButtonBox.StandardButton.Ok).autoDefault()
    before = state(app)
    QTest.keyClicks(editor, 'native prompt text')
    QTest.keyClick(editor, Qt.Key.Key_Return)
    assert dialog.result() == QDialog.DialogCode.Accepted and not dialog.isVisible()
    assert dialog.textValue() == 'native prompt text' and state(app) == before


def test_builtin_message_box_keeps_explicit_cancel_default(desktop):
    app = desktop
    box = QMessageBox(QMessageBox.Icon.Question, 'Native prompt', 'Keep this native default?',
                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, app.main)
    box.setDefaultButton(QMessageBox.StandardButton.Cancel)
    show(app, box)
    before = state(app)
    assert box.defaultButton() is box.button(QMessageBox.StandardButton.Cancel)
    QTest.keyClick(box, Qt.Key.Key_Return)
    assert not box.isVisible() and box.clickedButton() is box.button(QMessageBox.StandardButton.Cancel)
    assert state(app) == before
