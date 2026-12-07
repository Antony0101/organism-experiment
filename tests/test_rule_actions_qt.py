"""Rule request forms stay detached and run their authored behavior after Apply."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import json
import pytest
pytest.importorskip('PySide6')

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QLineEdit

from simworld import Brain, Custom, Move, Policy, Position, World
from simworld.actions import ActionDef
from simworld.brains import BRAINS, BRAIN_FUNCTIONS, brain, brain_function
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_brain_config import BrainConfigDialog
from simworld.editor.gui_rule_actions import RuleActionsDialog
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.rule_actions import action_choices


@pytest.fixture
def desktop(tmp_path):
    registries = [(registry, dict(registry.items())) for registry in (BRAINS, BRAIN_FUNCTIONS)]
    world = World(12, 10, seed=7)
    world.define_terrain('land', 0)
    world.fill_terrain('land')
    world.define_layer('food', dtype='float32', default=.5)
    world.define_layer('vector', dtype='float32', shape=(2,))
    world.settings.shuffle_actions = False
    calls = []

    @brain('qt_rule_custom')
    class CustomPolicy(Policy):
        def __init__(self, **params):
            calls.append('construct')
            world.rng.random()
            super().__init__(**params)

        def decide(self, world, entity):
            calls.append('decide')
            return None

    @brain_function('qt_rule_move')
    def choose_move(world, entity):
        calls.append('function')
        return Move(.25, 0)

    world.actions.register(ActionDef('qt_rule_remember', lambda w, e, a: calls.append('action'), cls=Custom))
    params = {'rules': [
        {'when': 'x >= 0', 'do': {'action': 'MOVE', 'dx': .5}, 'note': {'keep': [1, 2]}},
        {'do': [{'brain': 'random_walk', 'step': 0}], 'note': 'fallback'},
    ], 'aliases': {'horizontal': 'Position.x'}}
    entity = world.spawn(Position(4, 3), Brain('rule', deepcopy(params)), name='rule author')
    index = len(world._alloc.generations)
    world._alloc.generations.append((1 << 34) + 7)
    world._alloc.alive.append(False)
    world._alloc.free.append(index)
    target = world.spawn(Position(5, 3), name='full precision target')
    assert target > 1 << 64
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app._rule_entity, app._rule_target, app._rule_params, app._rule_calls = entity, target, params, calls
    app.session.select(entity)
    app.main.show()
    app.open_window('Entities')
    app.qt.processEvents()
    calls.clear()
    yield app
    app.shutdown()
    for registry, old in registries:
        registry._items.clear()
        registry._items.update(old)


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world), session.history.token,
            deepcopy(session.world.rng.bit_generator.state), tuple(session.selection), session.dirty)


def dialog(app, params=None):
    window = RuleActionsDialog(app, app._rule_params if params is None else params)
    window.show()
    app.qt.processEvents()
    return window


def control(window, name, value):
    widget = window.controls[name]
    if isinstance(widget, QComboBox):
        widget.setCurrentIndex(widget.findData(value))
    elif isinstance(widget, QCheckBox):
        widget.setChecked(value)
    else:
        widget.setText(str(value))


def rules(params):
    return params['rules']['rules'] if isinstance(params['rules'], dict) else params['rules']


def test_browse_requests_and_delegate_forms_never_execute_or_write_scene(desktop):
    before = snapshot(desktop.session)
    window = dialog(desktop)
    assert window.rules.count() == 2 and window.actions.count() == 1
    assert window.spec_kind.currentText() == 'move' and isinstance(window.controls['dx'], QLineEdit)
    assert window.advanced.isReadOnly()
    assert 'qt_rule_remember' not in action_choices(desktop.session.world)
    for name in action_choices(desktop.session.world):
        window.spec_kind.setCurrentText(name)
    window.spec_type.setCurrentText('Delegate policy')
    choices = {window.spec_kind.itemText(index) for index in range(window.spec_kind.count())}
    assert {'random_walk', 'seek_field', 'go_to', 'callable'} <= choices
    assert 'rule' not in choices and 'qt_rule_custom' not in choices
    for name in sorted(choices):
        window.spec_kind.setCurrentText(name)
    window.cancel_button.click()
    assert before == snapshot(desktop.session) and desktop._rule_calls == []


@pytest.mark.parametrize('do', [{'action': 'MOVE'}, [{'action': 'Move', 'dx': 1}], [],
                              [{'brain': 'random_walk'}]])
def test_noop_preserves_raw_request_names_defaults_shape_metadata_and_alias_envelope(desktop, do):
    params = {'rules': {'rules': [{'when': None, 'do': deepcopy(do), 'metadata': {'tags': [1]}}],
                        'aliases': {'horizontal': 'Position.x'}}, 'aliases': None}
    original, before = deepcopy(params), snapshot(desktop.session)
    window = dialog(desktop, params)
    window.apply_actions()
    assert window.result() == QDialog.DialogCode.Accepted and not window.error.text()
    assert window.result_params == original and params == original
    rules(window.result_params)[0]['metadata']['tags'].append(2)
    assert params == original and before == snapshot(desktop.session)


def test_typed_action_edit_preserves_conditions_metadata_and_other_rules(desktop):
    window = dialog(desktop)
    before = snapshot(desktop.session)
    control(window, 'dx', '.125')
    control(window, 'dy', '-.5')
    window.apply_button.click()
    assert window.result() == QDialog.DialogCode.Accepted
    result = window.result_params
    assert rules(result)[0]['do'] == [{'action': 'move', 'dx': .125, 'dy': -.5}]
    assert rules(result)[0]['when'] == desktop._rule_params['rules'][0]['when']
    assert rules(result)[0]['note'] == desktop._rule_params['rules'][0]['note']
    assert rules(result)[1:] == desktop._rule_params['rules'][1:]
    assert result['aliases'] == desktop._rule_params['aliases'] and before == snapshot(desktop.session)


def test_action_add_remove_reorder_and_rule_add_remove_reorder_preserve_first_match_order(desktop):
    before = snapshot(desktop.session)
    window = dialog(desktop)
    control(window, 'dx', '.25')
    window.add_action_button.click()
    window.spec_kind.setCurrentText('emit')
    control(window, 'field', 'food')
    control(window, 'amount', '2.5')
    window.action_up_button.click()
    assert window.spec_kind.currentText() == 'emit' and window.actions.currentRow() == 0
    window.action_down_button.click()
    window.add_action_button.click()
    window.remove_action_button.click()
    window.add_rule_button.click()
    assert window.rules.count() == 3 and window.actions.count() == 0
    window.add_action_button.click()
    control(window, 'dx', '-.25')
    window.rule_up_button.click()
    assert window.rules.currentRow() == 1
    window.rule_down_button.click()
    window.remove_rule_button.click()
    window.apply_actions()
    assert window.result() == QDialog.DialogCode.Accepted
    result = rules(window.result_params)
    assert len(result) == 2 and [spec['action'] for spec in result[0]['do']] == ['move', 'emit']
    assert result[0]['do'][0]['dx'] == .25 and result[0]['do'][1]['amount'] == 2.5
    assert result[1] == desktop._rule_params['rules'][1] and before == snapshot(desktop.session)


def test_empty_rules_and_explicit_append_examples_keep_envelope_aliases_and_existing_rules(desktop):
    params = {'rules': {'rules': [], 'aliases': {'horizontal': 'Position.x'}}, 'aliases': {}}
    before = snapshot(desktop.session)
    window = dialog(desktop, params)
    assert window.rules.count() == 0 and window.add_rule_button.isEnabled()
    assert window.append_preset_button.isEnabled() and not window.add_action_button.isEnabled()
    window.preset.setCurrentText('Move right')
    window.append_preset_button.click()
    first = deepcopy(rules(window.draft_params))
    assert len(first) == 1
    window.preset.setCurrentText('Seek a field when hungry')
    window.append_preset_button.click()
    assert len(rules(window.draft_params)) == 3 and rules(window.draft_params)[:1] == first
    window.preset.setCurrentText('Idle')
    window.append_preset_button.click()
    window.apply_actions()
    assert window.result() == QDialog.DialogCode.Accepted
    assert len(rules(window.result_params)) == 4 and rules(window.result_params)[-1] == {'do': []}
    assert window.result_params['rules']['aliases'] == params['rules']['aliases']
    assert window.result_params['aliases'] == {} and before == snapshot(desktop.session)


def test_delegate_form_has_typed_choices_booleans_integer_validation_and_nullable_step(desktop):
    window = dialog(desktop)
    window.spec_type.setCurrentText('Delegate policy')
    window.spec_kind.setCurrentText('seek_field')
    assert isinstance(window.controls['field'], QComboBox)
    assert window.controls['field'].findData('food') >= 0 and window.controls['field'].findData('vector') < 0
    assert isinstance(window.controls['eat'], QCheckBox)
    control(window, 'field', 'food')
    control(window, 'radius', '2.5')
    before = snapshot(desktop.session)
    window.apply_actions()
    assert window.isVisible() and window.error.text() and window.controls['radius'].text() == '2.5'
    assert window.result_params is None and before == snapshot(desktop.session)
    control(window, 'radius', '2')
    control(window, 'eat', False)
    window.add_action_button.click()
    window.spec_type.setCurrentText('Delegate policy')
    window.spec_kind.setCurrentText('random_walk')
    assert window.null_controls['step'].isChecked() and not window.controls['step'].isEnabled()
    window.null_controls['step'].setChecked(False)
    control(window, 'step', '.125')
    window.apply_actions()
    specs = rules(window.result_params)[0]['do']
    assert specs[0]['brain'] == 'seek_field' and specs[0]['radius'] == 2 and specs[0]['eat'] is False
    assert specs[1] == {'brain': 'random_walk', 'step': .125}


@pytest.mark.parametrize('kind,name,text', [('move', 'dx', 'nan'), ('move', 'dy', 'true'),
                                         ('move_to', 'x', 'inf'), ('attack', 'target', '1.5'),
                                         ('consume', 'amount', '-1')])
def test_invalid_typed_action_keeps_entered_text_and_model_unchanged(desktop, kind, name, text):
    window = dialog(desktop)
    window.spec_kind.setCurrentText(kind)
    if kind == 'move_to':
        control(window, 'y', '2')
    if kind == 'consume':
        control(window, 'field', 'food')
    control(window, name, text)
    before = snapshot(desktop.session)
    window.apply_actions()
    assert window.isVisible() and window.error.text() and window.controls[name].text() == text
    assert window.result_params is None and before == snapshot(desktop.session)
    window.reject()


def test_invalid_action_blocks_selection_switch_without_losing_current_input(desktop):
    window = dialog(desktop)
    control(window, 'dx', 'bad')
    window.rules.setCurrentRow(1)
    assert window.rules.currentRow() == window.current_index == 0 and window.error.text()
    assert window.controls['dx'].text() == 'bad'
    control(window, 'dx', '.75')
    window.rules.setCurrentRow(1)
    window.rules.setCurrentRow(0)
    assert window.controls['dx'].text() == '0.75'
    window.reject()


def test_actual_reference_picker_retains_full_id_without_numeric_rounding(desktop):
    before = snapshot(desktop.session)
    window = dialog(desktop)
    window.spec_kind.setCurrentText('attack')
    assert isinstance(window.controls['target'], QLineEdit)
    seen = []

    def choose():
        picker = window.reference_dialog
        seen.append(picker)
        assert desktop._modal_depth == 1
        picker.search.setText(str(desktop._rule_target))
        assert picker.targets.topLevelItemCount() == 2
        picker.targets.setCurrentItem(picker.targets.topLevelItem(1))
        picker.apply_button.click()

    QTimer.singleShot(0, choose)
    QTest.mouseClick(window.reference_buttons['target'], Qt.MouseButton.LeftButton)
    assert seen and desktop._modal_depth == 0
    assert window.controls['target'].text() == str(desktop._rule_target)
    window.apply_actions()
    assert rules(window.result_params)[0]['do'][0]['target'] == desktop._rule_target
    assert before == snapshot(desktop.session)


@pytest.mark.parametrize('spec', [{'action': 'qt_rule_remember', 'payload': {'keep': [1]}},
                                {'brain': 'qt_rule_custom', 'payload': {'keep': [1]}},
                                {'brain': 'rule', 'rules': []},
                                {'action': 'move', 'extension': {'keep': [1]}}])
def test_unsupported_rows_are_readonly_preserved_beside_supported_edits(desktop, spec):
    params = {'rules': [{'when': 'x >= 0', 'do': [deepcopy(spec), {'action': 'move'}], 'note': [1]}]}
    original, before = deepcopy(params), snapshot(desktop.session)
    window = dialog(desktop, params)
    assert window.advanced.isReadOnly() and not window.spec_kind.isEnabled() and not window.typed_panel.isEnabled()
    assert 'read-only' in window.summary.text()
    window.actions.setCurrentRow(1)
    assert window.spec_kind.isEnabled()
    control(window, 'dx', '.125')
    window.action_up_button.click()
    window.apply_actions()
    assert window.result() == QDialog.DialogCode.Accepted and not window.error.text()
    result = rules(window.result_params)[0]
    assert result['do'][1] == spec and result['do'][0]['dx'] == .125 and result['note'] == [1]
    assert params == original and before == snapshot(desktop.session) and desktop._rule_calls == []


def test_untouched_stale_requests_keep_raw_defaults_while_changed_and_new_requests_validate(desktop):
    stale = {'action': 'Attack', 'target': 1}  # Damage/range/steal deliberately omitted.
    params = {'rules': [{'do': [deepcopy(stale), {'action': 'move'}], 'note': ['keep']}]}
    before, original = snapshot(desktop.session), deepcopy(params)
    window = dialog(desktop, params)
    assert not window._unsupported and window.controls['target'].isEnabled()
    window.actions.setCurrentRow(1)
    assert window.current_action == 1 and not window.error.text()
    control(window, 'dx', '.125')
    window.action_up_button.click()
    window.actions.setCurrentRow(1)
    assert window._specs[1] == stale
    damage = window.controls['damage'].text()
    control(window, 'damage', '-1')
    window.actions.setCurrentRow(0)
    assert window.current_action == 1 and window.error.text()
    control(window, 'damage', damage)
    window.actions.setCurrentRow(0)
    assert window.current_action == 0 and not window.error.text()
    window.apply_actions()
    assert window.result() == QDialog.DialogCode.Accepted
    assert rules(window.result_params)[0]['do'][1] == stale
    assert rules(window.result_params)[0]['do'][0]['dx'] == .125
    assert rules(window.result_params)[0]['note'] == ['keep'] and params == original

    # A newly selected action starts with a thin spec. Unchanged blank controls
    # must still fail shared validation, while remaining editable for correction.
    new = dialog(desktop, {'rules': [{'do': []}]})
    new.add_action_button.click()
    new.spec_kind.setCurrentText('move_to')
    assert not new._unsupported and new.controls['x'].isEnabled()
    new.apply_actions()
    assert new.result() != QDialog.DialogCode.Accepted and new.error.text()
    control(new, 'x', '2')
    control(new, 'y', '3')
    new.apply_actions()
    assert new.result() == QDialog.DialogCode.Accepted
    assert rules(new.result_params)[0]['do'] == [{'action': 'move_to', 'x': 2., 'y': 3.}]
    assert before == snapshot(desktop.session) and desktop._rule_calls == []


def test_unsupported_do_shape_and_replaced_builtin_remain_advanced_without_data_loss(desktop):
    desktop.session.world.actions.defs['move'].cls = Custom
    params = {'rules': [{'do': {'action': 'move', 'dx': 1}}, {'do': 'custom expression'}]}
    before = snapshot(desktop.session)
    window = dialog(desktop, params)
    assert not window.spec_kind.isEnabled() and 'move' not in action_choices(desktop.session.world)
    window.rules.setCurrentRow(1)
    assert not window.add_action_button.isEnabled() and 'custom expression' in window.advanced.toPlainText()
    window.apply_actions()
    assert window.result_params == params and before == snapshot(desktop.session)


@pytest.mark.parametrize('accept_child,accept_parent', [(False, False), (True, False), (True, True)])
def test_actual_parent_child_modal_acceptance_requires_separate_outer_apply(desktop, accept_child, accept_parent):
    before = snapshot(desktop.session)
    parent = BrainConfigDialog(desktop, desktop._rule_entity)
    parent.show()
    desktop.qt.processEvents()
    seen = []

    def edit():
        child = parent.actions_dialog
        seen.append(child)
        assert desktop._modal_depth == 1 and child.isVisible()
        control(child, 'dx', '.125')
        (child.apply_button if accept_child else child.cancel_button).click()

    QTimer.singleShot(0, edit)
    QTest.mouseClick(parent.rule_actions_button, Qt.MouseButton.LeftButton)
    assert seen and desktop._modal_depth == 0 and before == snapshot(desktop.session)
    assert (rules(parent.current_params())[0]['do'][0]['dx'] == .125 if accept_child
            else rules(parent.current_params())[0]['do']['dx'] == .5)
    (parent.apply_button if accept_parent else parent.cancel_button).click()
    if accept_parent:
        component = desktop.session.world.get(desktop._rule_entity, 'Brain')
        assert component.params['rules'][0]['do'][0]['dx'] == .125 and len(desktop.session.history) == 1
    else:
        assert before == snapshot(desktop.session)


def test_authored_rule_actions_execute_in_order_and_step_stop_undo_restore_configuration(desktop):
    app, session = desktop, desktop.session
    component = session.world.get(app._rule_entity, 'Brain')
    original = component.get_policy()
    before = snapshot(session)
    parent = BrainConfigDialog(app, app._rule_entity)
    parent.show()

    def edit():
        child = parent.actions_dialog
        control(child, 'dx', '.25')
        child.add_action_button.click()
        child.spec_type.setCurrentText('Delegate policy')
        child.spec_kind.setCurrentText('callable')
        control(child, 'fn', 'qt_rule_move')
        child.apply_actions()

    QTimer.singleShot(0, edit)
    parent.rule_actions_button.click()
    assert app._rule_calls == [] and before == snapshot(session)
    parent.apply_changes()
    assert parent.result() == QDialog.DialogCode.Accepted and not app.last_error
    assert component.policy is None and len(session.history) == 1 and app._rule_calls == []
    edited = snapshot(session)
    app.call(session.step_once)
    assert not app.last_error and app._rule_calls == ['function'] and session.world.tick == 1
    assert session.world.get(app._rule_entity, 'Position') == Position(4.5, 3)
    app.call(session.stop)
    assert not app.last_error and edited == snapshot(session)
    app.call(session.undo)
    assert not app.last_error and before == snapshot(session)
    assert session.world.get(app._rule_entity, 'Brain').get_policy().params == original.params
    app.call(session.redo)
    assert not app.last_error and edited == snapshot(session)
