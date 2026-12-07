"""Typed Brain configuration is detached until one validated Apply."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import json
import pytest
pytest.importorskip('PySide6')

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QLineEdit

from simworld import Brain, Move, Position, World
from simworld.brains import BRAINS, BRAIN_FUNCTIONS, Policy, brain, brain_function
from simworld.registry import COMPONENTS
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_brain_config import BrainConfigDialog
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    registries = [(registry, dict(registry.items())) for registry in (BRAINS, BRAIN_FUNCTIONS)]
    world = World(12, 10, seed=7)
    world.define_terrain('land', 0)
    world.fill_terrain('land')
    world.define_layer('food', dtype='float32', default=.5)
    world.define_layer('mask', dtype='bool', default=True)
    world.define_layer('vector', dtype='float32', shape=(2,))
    world.define_layer('complex', dtype='complex64')
    calls = []

    @brain('qt_custom_config')
    class CustomConfig(Policy):
        def __init__(self, **params):
            calls.append('construct')
            world.rng.random()
            super().__init__(**params)

        def decide(self, world, entity):
            calls.append('decide')
            return None

    @brain_function('qt_config_move')
    def choose_move(world, entity):
        calls.append('function')
        return Move(1, 0)

    entity = world.spawn(Position(4, 3), Brain(), name='configured entity')
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app._brain_entity, app._brain_calls = entity, calls
    app.session.select(entity)
    app.main.show()
    app._brain_window = app.open_window('Entities')
    app.qt.processEvents()
    calls.clear()
    yield app
    app.shutdown()
    for registry, old in registries:
        registry._items.clear()
        registry._items.update(old)


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world), session.history.token,
            deepcopy(session.world.resources['rng'].bit_generator.state), tuple(session.selection), session.dirty)


def configuration(app):
    return app.session.world.get(app._brain_entity, 'Brain')


def dialog(app, kind=None):
    window = BrainConfigDialog(app, app._brain_entity)
    window.show()
    app.qt.processEvents()
    if kind is not None:
        window.kind.setCurrentText(kind)
    return window


def set_control(window, name, value):
    widget = window.controls[name]
    if isinstance(widget, QCheckBox):
        widget.setChecked(value)
    elif isinstance(widget, QComboBox):
        widget.setCurrentText(value)
    else:
        widget.setText(str(value))


def test_unchanged_automatic_defaults_are_noop_and_keep_existing_policy_cache(desktop):
    app, session = desktop, desktop.session
    component = configuration(app)
    cache = component.get_policy()
    before = snapshot(session)
    window = dialog(app)
    assert window.kind.currentText() == 'random_walk' and not window.advanced_toggle.isChecked()
    assert window.automatic_step.isChecked() and isinstance(window.controls['step'], QLineEdit)
    assert not window.controls['step'].isEnabled() and window.explanation.text()
    window.apply_changes()
    assert window.result() == QDialog.DialogCode.Accepted and not app.last_error
    assert component.params == {} and component.policy is cache and before == snapshot(session)
    assert not len(session.history)


def test_browsing_every_builtin_and_custom_form_never_constructs_or_decides(desktop):
    app = desktop
    before = snapshot(app.session)
    window = dialog(app)
    for name in ('seek_field', 'go_to', 'callable', 'rule', 'qt_custom_config', 'random_walk'):
        window.kind.setCurrentText(name)
        assert window.kind.currentText() == name and window.explanation.text()
    window.cancel_button.click()
    assert window.result() == QDialog.DialogCode.Rejected
    assert before == snapshot(app.session) and app._brain_calls == []


def test_actual_configure_button_opens_modal_dialog_and_cancel_is_neutral(desktop):
    app, entities = desktop, desktop._brain_window
    before, seen = snapshot(app.session), []
    assert entities.configure_brain_button.isEnabled()

    def cancel():
        seen.append(entities.brain_dialog)
        assert app._modal_depth == 1 and entities.brain_dialog.isVisible()
        entities.brain_dialog.kind.setCurrentText('qt_custom_config')
        entities.brain_dialog.cancel_button.click()

    QTimer.singleShot(0, cancel)
    QTest.mouseClick(entities.configure_brain_button, Qt.MouseButton.LeftButton)
    assert seen and app._modal_depth == 0 and before == snapshot(app.session) and app._brain_calls == []


def test_explicit_random_walk_step_commits_once_and_restores_actual_policy_on_undo(desktop):
    app, session = desktop, desktop.session
    component = configuration(app)
    original = component.get_policy()
    before = snapshot(session)
    window = dialog(app)
    window.automatic_step.setChecked(False)
    set_control(window, 'step', '.25')
    window.apply_changes()
    assert window.result() == QDialog.DialogCode.Accepted and not app.last_error
    assert component.params == {'step': .25} and component.policy is None and len(session.history) == 1
    assert component.get_policy().step == .25
    after = snapshot(session)
    app.call(session.undo)
    assert not app.last_error and before == snapshot(session) and component.get_policy().step is None
    assert component.policy is not original  # History restores detached runtime state.
    app.call(session.redo)
    assert not app.last_error and after == snapshot(session) and component.get_policy().step == .25


def test_automatic_step_can_replace_explicit_step_with_none(desktop):
    component = configuration(desktop)
    component.params = {'step': .75}
    window = dialog(desktop)
    assert not window.automatic_step.isChecked() and window.controls['step'].text() == '0.75'
    window.automatic_step.setChecked(True)
    assert not window.controls['step'].isEnabled()
    window.apply_changes()
    assert window.result() == QDialog.DialogCode.Accepted and component.params == {'step': None}


def test_seek_field_uses_live_scalar_choices_and_typed_boolean_and_number_controls(desktop):
    window = dialog(desktop, 'seek_field')
    assert isinstance(window.controls['field'], QComboBox)
    choices = {window.controls['field'].itemText(index) for index in range(window.controls['field'].count())}
    assert {'food', 'mask', 'terrain'} <= choices and 'vector' not in choices and 'complex' not in choices
    assert isinstance(window.controls['eat'], QCheckBox) and window.controls['eat'].isChecked()
    assert isinstance(window.controls['avoid_impassable'], QCheckBox)
    assert window.controls['radius'].text() == '3'
    for name, value in {'field': 'food', 'radius': '4', 'bite': '2.5',
                        'eat': False, 'avoid_impassable': False}.items():
        set_control(window, name, value)
    window.apply_changes()
    assert window.result() == QDialog.DialogCode.Accepted and not desktop.last_error
    component = configuration(desktop)
    assert component.kind == 'seek_field'
    assert component.params == {'field': 'food', 'radius': 4, 'bite': 2.5, 'eat_threshold': .05,
                                'min_signal': .001, 'avoid_impassable': False, 'eat': False}
    assert component.policy is None


def test_go_to_required_coordinates_validate_then_allow_outside_destination(desktop):
    window = dialog(desktop, 'go_to')
    before = snapshot(desktop.session)
    window.controls['x'].setText('')
    window.apply_changes()
    assert window.isVisible() and window.error.text() and before == snapshot(desktop.session)
    set_control(window, 'x', '-20')
    set_control(window, 'y', '500')
    set_control(window, 'retry', '0')
    window.apply_changes()
    assert window.result() == QDialog.DialogCode.Accepted and not desktop.last_error
    assert configuration(desktop).params == {'x': -20., 'y': 500., 'arrive': .1, 'retry': 0}


def test_callable_selection_only_executes_on_step_and_stop_undo_restore_behavior(desktop):
    app, session = desktop, desktop.session
    before = snapshot(session)
    original_cache = configuration(app).get_policy()
    window = dialog(app, 'callable')
    assert isinstance(window.controls['fn'], QComboBox)
    set_control(window, 'fn', 'qt_config_move')
    assert app._brain_calls == []
    window.apply_changes()
    assert window.result() == QDialog.DialogCode.Accepted and not app.last_error and app._brain_calls == []
    assert configuration(app).kind == 'callable' and configuration(app).policy is None
    edited = snapshot(session)
    app.call(session.step_once)
    assert not app.last_error and app._brain_calls == ['function'] and session.world.tick == 1
    position = session.world.get(app._brain_entity, 'Position')
    assert (position.x, position.y) == (5, 3) and configuration(app).get_policy().params == {'fn': 'qt_config_move'}
    app.call(session.stop)
    assert not app.last_error and edited == snapshot(session)
    app.call(session.undo)
    assert not app.last_error and before == snapshot(session)
    assert configuration(app).get_policy().step == original_cache.step is None
    app.call(session.redo)
    assert not app.last_error and edited == snapshot(session)


def test_custom_policy_uses_advanced_json_without_constructor_or_rng_on_apply(desktop):
    app = desktop
    before_rng = deepcopy(app.session.world.rng.bit_generator.state)
    window = dialog(app, 'qt_custom_config')
    assert window.advanced_toggle.isChecked() and not window.controls
    params = {'nested': {'weights': [1, 2]}, 'enabled': True}
    window.advanced.setPlainText(json.dumps(params))
    window.apply_changes()
    assert window.result() == QDialog.DialogCode.Accepted and not app.last_error
    assert configuration(app).kind == 'qt_custom_config' and configuration(app).params == params
    assert app._brain_calls == [] and app.session.world.rng.bit_generator.state == before_rng
    params['nested']['weights'].append(3)
    assert configuration(app).params['nested']['weights'] == [1, 2]


def test_replaced_builtin_name_is_custom_advanced_and_is_never_instantiated(desktop, monkeypatch):
    class ReplacedRandomWalk(Policy):
        def __init__(self, **params):
            pytest.fail('Opening a replaced builtin must not instantiate it')

    monkeypatch.setitem(BRAINS._items, 'random_walk', ReplacedRandomWalk)
    before = snapshot(desktop.session)
    window = dialog(desktop)
    assert window.advanced_toggle.isChecked() and not window.controls
    window.cancel_button.click()
    assert before == snapshot(desktop.session)


def test_unknown_existing_builtin_params_remain_visible_and_are_not_silently_discarded(desktop):
    component = configuration(desktop)
    component.params = {'step': .5, 'old_extension': {'nested': [1]}}
    before = snapshot(desktop.session)
    window = dialog(desktop)
    assert window.advanced_toggle.isChecked()
    assert json.loads(window.advanced.toPlainText()) == component.params
    window.apply_changes()
    assert window.isVisible() and 'unknown' in window.error.text().casefold()
    assert before == snapshot(desktop.session)
    window.reject()


def test_switching_advanced_preserves_current_typed_values_and_can_return_without_loss(desktop):
    window = dialog(desktop)
    window.automatic_step.setChecked(False)
    set_control(window, 'step', '.75')
    before = snapshot(desktop.session)
    window.advanced_toggle.setChecked(True)
    assert json.loads(window.advanced.toPlainText())['step'] == .75
    window.advanced.setPlainText('{"step": 0.5}')
    window.advanced_toggle.setChecked(False)
    assert not window.automatic_step.isChecked() and window.controls['step'].text() == '0.5'
    window.reject()
    assert before == snapshot(desktop.session)


@pytest.mark.parametrize('text', ['{bad', '[]', '{"step": true}', '{"step": NaN}',
                                 '{"step": 1e999}', '{"unknown": 1}'])
def test_invalid_advanced_json_or_parameters_leave_dialog_and_world_unchanged(desktop, text):
    window = dialog(desktop)
    window.advanced_toggle.setChecked(True)
    window.advanced.setPlainText(text)
    before = snapshot(desktop.session)
    window.apply_changes()
    assert window.isVisible() and window.error.text() and window.advanced.toPlainText() == text
    assert before == snapshot(desktop.session)
    window.reject()


@pytest.mark.parametrize('kind,field,text', [('random_walk', 'step', '-1'), ('random_walk', 'step', 'nan'),
                                          ('random_walk', 'step', 'inf'), ('random_walk', 'step', 'true'),
                                          ('seek_field', 'radius', '1.5'), ('seek_field', 'bite', '-1'),
                                          ('go_to', 'retry', '2.5')])
def test_invalid_typed_number_never_changes_configuration(desktop, kind, field, text):
    window = dialog(desktop, kind)
    if kind == 'random_walk':
        window.automatic_step.setChecked(False)
    elif kind == 'seek_field':
        set_control(window, 'field', 'food')
    else:
        set_control(window, 'x', '1')
        set_control(window, 'y', '2')
    set_control(window, field, text)
    before = snapshot(desktop.session)
    window.apply_changes()
    assert window.isVisible() and window.error.text() and window.controls[field].text() == text
    assert before == snapshot(desktop.session)
    window.reject()


@pytest.mark.parametrize('stale', ['base', 'instance', 'component', 'entity', 'brain_class', 'policy_class',
                                 'world', 'epoch'])
def test_changed_configuration_target_or_policy_identity_rejects_apply(desktop, monkeypatch, stale):
    app, session = desktop, desktop.session
    window = dialog(app)
    window.automatic_step.setChecked(False)
    set_control(window, 'step', '.25')
    if stale == 'base':
        configuration(app).params['step'] = .75
    elif stale == 'instance':
        session.world.add(app._brain_entity, Brain())
    elif stale == 'component':
        session.world.remove(app._brain_entity, 'Brain')
    elif stale == 'entity':
        session.world.despawn(app._brain_entity)
    elif stale == 'brain_class':
        monkeypatch.setattr(COMPONENTS.get('Brain'), 'cls', type('ReplacementBrain', (), {}))
    elif stale == 'policy_class':
        monkeypatch.setitem(BRAINS._items, 'random_walk', type('ReplacementPolicy', (Policy,), {}))
    elif stale == 'world':
        app.call(session.new_scene, 5, 4)
    else:
        monkeypatch.setattr(app.controller, 'epoch', app.controller.epoch + 1)
    before = snapshot(session)
    window.apply_changes()
    assert window.isVisible() and window.error.text() and before == snapshot(session)
    window.reject()


def test_existing_kind_or_params_field_draft_blocks_apply_without_overwriting_it(desktop):
    app, session, entities = desktop, desktop.session, desktop._brain_window
    row = entities.form.rows[f'entity.{app._brain_entity}.Brain.params']
    row.input.setText('{"step": 0.8}')
    window = dialog(app)
    window.automatic_step.setChecked(False)
    set_control(window, 'step', '.25')
    before = snapshot(session)
    window.apply_changes()
    assert window.isVisible() and 'draft' in window.error.text().casefold()
    assert row.pending and row.input.text() == '{"step": 0.8}' and before == snapshot(session)
    window.reject()


def test_removed_layer_or_function_is_revalidated_on_apply(desktop):
    app = desktop
    window = dialog(app, 'seek_field')
    set_control(window, 'field', 'food')
    app.session.world.layers.pop('food')
    before = snapshot(app.session)
    window.apply_changes()
    assert window.isVisible() and window.error.text() and before == snapshot(app.session)
    window.reject()
    window = dialog(app, 'callable')
    set_control(window, 'fn', 'qt_config_move')
    BRAIN_FUNCTIONS._items.pop('qt_config_move')
    before = snapshot(app.session)
    window.apply_changes()
    assert window.isVisible() and window.error.text() and before == snapshot(app.session)
    window.reject()


def test_preview_disables_configure_and_rejects_an_already_open_form(desktop):
    app, session = desktop, desktop.session
    window = dialog(app)
    window.automatic_step.setChecked(False)
    set_control(window, 'step', '.25')
    app.call(session.play)
    before = snapshot(session)
    assert not app._brain_window.configure_brain_button.isEnabled()
    window.apply_changes()
    assert window.isVisible() and window.error.text() and before == snapshot(session)
    window.reject()
