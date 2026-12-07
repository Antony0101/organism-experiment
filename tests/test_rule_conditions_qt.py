"""Structured condition edits preserve rule actions and wait for Brain Apply."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import json
import pytest
pytest.importorskip('PySide6')

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QComboBox, QDialog

from simworld import Brain, Position, World
from simworld.brains import RuleBrain
from simworld.modules.metabolism import Energy
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_brain_config import BrainConfigDialog
from simworld.editor.gui_rule_conditions import RuleConditionsDialog
from simworld.editor.rule_conditions import condition_rows
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    world = World(12, 10, seed=7)
    world.define_terrain('land', 0)
    world.fill_terrain('land')
    world.define_layer('food', dtype='float32', default=.5)
    params = {'rules': [
        {'when': "hungry < 5 and terrain == 'land'", 'do': {'action': 'move', 'dx': 1, 'dy': 0},
         'note': {'author': 'retained', 'tags': ['first']}},
        {'when': [{'lhs': 'Position.x', 'op': '>=', 'rhs': 0}],
         'do': [{'brain': 'random_walk', 'step': 0}], 'note': 'second'},
        {'do': {'action': 'move', 'dx': -1, 'dy': 0}, 'note': 'fallback'},
    ], 'aliases': {'hungry': 'Energy.value'}}
    entity = world.spawn(Position(4, 3), Energy(3, 100), Brain('rule', deepcopy(params)), name='rule entity')
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app._rule_entity, app._rule_params = entity, params
    app.session.select(entity)
    app.main.show()
    app.open_window('Entities')
    app.qt.processEvents()
    yield app
    app.shutdown()


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world), session.history.token,
            deepcopy(session.world.resources['rng'].bit_generator.state), tuple(session.selection), session.dirty)


def dialog(app, params=None):
    window = RuleConditionsDialog(app, app._rule_params if params is None else params)
    window.show()
    app.qt.processEvents()
    return window


def operand(window, row, column, text):
    widget = window.conditions.cellWidget(row, column)
    assert isinstance(widget, QComboBox)
    if column == 1:
        widget.setCurrentText(text)
    else:
        assert widget.isEditable()
        widget.setEditText(text)


def rules_data(params):
    return params['rules']['rules'] if isinstance(params['rules'], dict) else params['rules']


def test_existing_and_conditions_have_editable_operands_six_operators_and_readable_summary(desktop):
    before = snapshot(desktop.session)
    window = dialog(desktop)
    assert window.rules.count() == 3 and window.rules.currentRow() == 0
    assert window.conditions.rowCount() == 2 and window.conditions.columnCount() == 3
    assert window.conditions.cellWidget(0, 0).currentText() == 'hungry'
    assert window.conditions.cellWidget(0, 2).currentText() == '5'
    assert window.conditions.cellWidget(1, 2).currentText() == "'land'"
    operators = window.conditions.cellWidget(0, 1)
    assert {operators.itemText(index) for index in range(operators.count())} == {'<', '<=', '>', '>=', '==', '!='}
    suggestions = window.conditions.cellWidget(0, 0)
    available = {suggestions.itemText(index) for index in range(suggestions.count())}
    assert {'hungry', 'Position.x', 'terrain', 'random', 'field:food'} <= available
    assert 'hungry' in window.summary.text() and 'land' in window.summary.text()
    assert window.advanced.isReadOnly() and before == snapshot(desktop.session)
    window.reject()


@pytest.mark.parametrize('when', ["energy < 5 and terrain == 'land'",
                                 {'lhs': 'Position.x', 'op': '>=', 'rhs': 0},
                                 [{'lhs': 'energy', 'op': '<', 'rhs': 5}, 'x >= 0'], None, 'absent'])
def test_unchanged_condition_representations_and_unrelated_rule_data_roundtrip_exactly(desktop, when):
    params = {'rules': [{'do': {'action': 'move', 'dx': 1, 'dy': 0}, 'metadata': {'keep': [1, 2]}}],
              'aliases': {'alias_x': 'Position.x'}}
    if when != 'absent':
        params['rules'][0]['when'] = when
    source = deepcopy(params)
    before = snapshot(desktop.session)
    window = dialog(desktop, params)
    window.apply_conditions()
    assert window.result() == QDialog.DialogCode.Accepted and not window.error.text()
    assert window.result_params == source and params == source
    window.result_params['rules'][0]['metadata']['keep'].append(3)
    assert params == source and before == snapshot(desktop.session)
    RuleBrain(params['rules'], aliases=params['aliases'])


@pytest.mark.parametrize('op', ['<', '<=', '>', '>=', '==', '!='])
def test_changed_operator_and_numeric_value_compile_through_existing_declarative_parser(desktop, op):
    source = deepcopy(desktop._rule_params)
    window = dialog(desktop)
    operand(window, 0, 1, op)
    operand(window, 0, 2, '2.5')
    window.apply_conditions()
    assert window.result() == QDialog.DialogCode.Accepted and not window.error.text()
    result = window.result_params
    rows = condition_rows(result['rules'][0]['when'], result['aliases'])
    assert rows[0].op == op and str(rows[0].rhs) == '2.5'
    assert result['rules'][0]['do'] == source['rules'][0]['do']
    assert result['rules'][0]['note'] == source['rules'][0]['note']
    assert result['rules'][1:] == source['rules'][1:] and result['aliases'] == source['aliases']
    RuleBrain(result['rules'], aliases=result['aliases'])
    assert desktop._rule_params == source


def test_quoted_terrain_and_and_clause_order_remain_literal_and_do_not_draw_rng(desktop):
    window = dialog(desktop)
    before = snapshot(desktop.session)
    operand(window, 0, 0, 'random')
    operand(window, 0, 2, '.75')
    operand(window, 1, 2, '"land and shore"')
    window.apply_conditions()
    assert window.result() == QDialog.DialogCode.Accepted
    rows = condition_rows(window.result_params['rules'][0]['when'], window.result_params['aliases'])
    assert rows[0].lhs == 'random' and rows[1].lhs == 'terrain'
    assert rows[1].rhs == '"land and shore"'
    RuleBrain(window.result_params['rules'], aliases=window.result_params['aliases'])
    assert before == snapshot(desktop.session)


def test_add_move_and_remove_conditions_preserve_order_and_only_edit_when(desktop):
    window = dialog(desktop)
    source = deepcopy(desktop._rule_params)
    window.add_button.click()
    assert window.conditions.rowCount() == 3
    operand(window, 2, 0, 'field:food')
    operand(window, 2, 1, '>=')
    operand(window, 2, 2, '.25')
    window.conditions.setCurrentCell(2, 0)
    window.up_button.click()
    assert window.conditions.cellWidget(1, 0).currentText() == 'field:food'
    window.down_button.click()
    assert window.conditions.cellWidget(2, 0).currentText() == 'field:food'
    window.conditions.setCurrentCell(1, 0)
    window.remove_button.click()
    assert window.conditions.rowCount() == 2
    window.apply_conditions()
    assert window.result() == QDialog.DialogCode.Accepted
    result = window.result_params
    rows = condition_rows(result['rules'][0]['when'], result['aliases'])
    assert [row.lhs for row in rows] == ['hungry', 'field:food']
    assert result['rules'][0]['do'] == source['rules'][0]['do'] and result['rules'][1:] == source['rules'][1:]
    RuleBrain(result['rules'], aliases=result['aliases'])


def test_switching_existing_rules_keeps_each_condition_draft_without_writing_model(desktop):
    window = dialog(desktop)
    before = snapshot(desktop.session)
    operand(window, 0, 2, '2')
    window.rules.setCurrentRow(1)
    operand(window, 0, 2, '1')
    window.rules.setCurrentRow(0)
    assert window.conditions.cellWidget(0, 2).currentText() == '2'
    window.apply_conditions()
    assert window.result() == QDialog.DialogCode.Accepted
    result = window.result_params
    assert str(condition_rows(result['rules'][0]['when'], result['aliases'])[0].rhs) == '2'
    assert str(condition_rows(result['rules'][1]['when'], result['aliases'])[0].rhs) == '1'
    assert before == snapshot(desktop.session)


def test_unsupported_expression_is_readonly_preserved_and_does_not_block_other_rule_edits(desktop):
    params = deepcopy(desktop._rule_params)
    params['rules'][0]['when'] = 'unsupported(expression) > 2'
    original = deepcopy(params)
    before = snapshot(desktop.session)
    window = dialog(desktop, params)
    assert window.advanced.isReadOnly() and 'unsupported(expression)' in window.advanced.toPlainText()
    assert not window.add_button.isEnabled() and not window.remove_button.isEnabled()
    assert not window.up_button.isEnabled() and not window.down_button.isEnabled()
    assert window.conditions.rowCount() == 0 or not window.conditions.isEnabled()
    window.rules.setCurrentRow(1)
    assert window.add_button.isEnabled()
    operand(window, 0, 2, '1')
    window.apply_conditions()
    assert window.result() == QDialog.DialogCode.Accepted
    assert window.result_params['rules'][0] == original['rules'][0]
    assert window.result_params['rules'][1]['when'] != original['rules'][1]['when']
    assert params == original and before == snapshot(desktop.session)


@pytest.mark.parametrize('column,text', [(0, 'unknown_operand'), (0, 'abs(energy)'),
                                       (2, 'not a numeric literal'), (2, "'unterminated"),
                                       (2, 'NaN'), (0, 'field:missing')])
def test_invalid_operand_stays_available_for_correction_and_cancel_is_neutral(desktop, column, text):
    window = dialog(desktop)
    before = snapshot(desktop.session)
    operand(window, 0, column, text)
    window.apply_conditions()
    assert window.isVisible() and window.error.text()
    assert window.conditions.cellWidget(0, column).currentText() == text
    assert before == snapshot(desktop.session)
    window.cancel_button.click()
    assert window.result() == QDialog.DialogCode.Rejected and before == snapshot(desktop.session)


def test_nested_rule_envelope_and_aliases_preserve_location_and_precedence(desktop):
    params = {'rules': {'rules': deepcopy(desktop._rule_params['rules']),
                        'aliases': {'hungry': 'Energy.value', 'local_x': 'Position.x'}},
              'aliases': {'hungry': 'Position.x'}}
    before = deepcopy(params)
    window = dialog(desktop, params)
    operand(window, 0, 2, '2')
    window.apply_conditions()
    assert window.result() == QDialog.DialogCode.Accepted
    result = window.result_params
    assert isinstance(result['rules'], dict) and result['rules']['aliases'] == before['rules']['aliases']
    assert result['aliases'] == before['aliases'] and params == before
    assert result['rules']['rules'][0]['do'] == before['rules']['rules'][0]['do']
    RuleBrain(result['rules'], aliases=result['aliases'])


def test_empty_rule_list_explains_scope_and_has_no_action_or_rule_creation(desktop):
    before = snapshot(desktop.session)
    window = dialog(desktop, {'rules': []})
    assert window.rules.count() == 0 and window.conditions.rowCount() == 0
    assert not window.add_button.isEnabled()
    assert window.summary.text()
    window.apply_conditions()
    assert window.result() == QDialog.DialogCode.Accepted and window.result_params == {'rules': []}
    assert before == snapshot(desktop.session)


def test_no_current_rule_disables_condition_controls_without_targeting_the_last_rule(desktop):
    before = snapshot(desktop.session)
    window = dialog(desktop)
    window.rules.setCurrentRow(-1)
    assert window.current_index == -1 and window.conditions.rowCount() == 0
    assert not window.conditions.isEnabled()
    assert all(not button.isEnabled() for button in (window.add_button, window.remove_button,
                                                    window.up_button, window.down_button))
    assert 'select' in window.summary.text().casefold()
    window.apply_conditions()
    assert window.result() == QDialog.DialogCode.Accepted and window.result_params == desktop._rule_params
    assert before == snapshot(desktop.session)


def edit_nested(parent, callback):
    seen = []

    def drive():
        seen.append(parent.conditions_dialog)
        callback(parent.conditions_dialog)

    QTimer.singleShot(0, drive)
    parent.rule_conditions_button.click()
    assert seen


def test_parent_rule_editor_requires_outer_apply_and_cancel_discards_detached_edit(desktop):
    app = desktop
    before = snapshot(app.session)
    parent = BrainConfigDialog(app, app._rule_entity)
    parent.show()
    assert parent.rule_conditions_button.isEnabled()

    def edit(window):
        operand(window, 0, 2, '2')
        window.apply_button.click()

    edit_nested(parent, edit)
    assert before == snapshot(app.session)
    assert str(condition_rows(rules_data(parent.current_params())[0]['when'], parent.current_params()['aliases'])[0].rhs) == '2'
    parent.cancel_button.click()
    assert before == snapshot(app.session)


def test_outer_apply_changes_real_rules_and_stop_undo_redo_restore_behavior(desktop):
    app, session = desktop, desktop.session
    # Keep the fallback simple so changing this condition changes actual movement.
    component = session.world.get(app._rule_entity, 'Brain')
    component.params = {'rules': [component.params['rules'][0], component.params['rules'][2]],
                        'aliases': component.params['aliases']}
    old_policy = component.get_policy()
    before = snapshot(session)
    parent = BrainConfigDialog(app, app._rule_entity)
    parent.show()

    def edit(window):
        operand(window, 0, 2, '2')
        window.apply_conditions()

    edit_nested(parent, edit)
    assert before == snapshot(session) and component.policy is old_policy
    parent.apply_changes()
    assert parent.result() == QDialog.DialogCode.Accepted and not app.last_error
    assert len(session.history) == 1 and component.policy is None
    after = snapshot(session)
    app.call(session.step_once)
    assert not app.last_error and session.world.get(app._rule_entity, 'Position').x == 3
    app.call(session.stop)
    assert not app.last_error and after == snapshot(session)
    app.call(session.undo)
    assert not app.last_error and before == snapshot(session)
    app.call(session.step_once)
    assert not app.last_error and session.world.get(app._rule_entity, 'Position').x == 5
    app.call(session.stop)
    assert not app.last_error and before == snapshot(session)
    app.call(session.redo)
    assert not app.last_error and after == snapshot(session)


def test_parent_advanced_json_stays_advanced_and_receives_only_detached_condition_changes(desktop):
    app = desktop
    before = snapshot(app.session)
    parent = BrainConfigDialog(app, app._rule_entity)
    parent.show()
    parent.advanced_toggle.setChecked(True)

    def edit(window):
        operand(window, 0, 2, '2')
        window.apply_conditions()

    edit_nested(parent, edit)
    assert parent.advanced_toggle.isChecked()
    result = json.loads(parent.advanced.toPlainText())
    assert str(condition_rows(result['rules'][0]['when'], result['aliases'])[0].rhs) == '2'
    assert result['rules'][0]['do'] == app._rule_params['rules'][0]['do']
    assert before == snapshot(app.session)
    parent.reject()
