"""Supplemental physical-input probe for the EV2-064–073 implementation batch.

This is deliberately separate from the later EV2-077 inspector phase gate.
Fixture construction is headless setup. Claimed editing actions enter through
xdotool; Qt is used for observable widget geometry, assertions and event waits.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import traceback

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop_native_runner import check_display


def build_fixture():
    """Static instance/type/reference/policy examples; not editor operations."""
    from simworld import Appearance, Brain, Energy, Policy, Position, World, brain, brain_function, component, prop
    from simworld.ecs import EntityAllocator

    @component
    class NativeInspectorData:
        value: float = prop(2., min=0, max=100, tooltip='A constrained instance value.')
        notes: dict = prop(default_factory=dict)
        target: int = prop(0, widget='entity')

    @brain_function('native_inspector_rest')
    def native_inspector_rest(world, entity):
        return None

    @brain('native_inspector_custom')
    class NativeInspectorPolicy(Policy):
        def __init__(self, increment=1):
            super().__init__(increment=increment)
            self.increment = increment
            self.count = 0

        def decide(self, world, entity):
            self.count += self.increment
            return None

    world = World(18, 12, seed=7303, cell_size=1, shuffle_actions=False)
    world.define_terrain('land', 0, color=(65, 110, 55))
    world.define_terrain('wet and cold', 4, color=(45, 90, 170), passable=False)
    world.fill_terrain('land')
    world.define_field('food', initial=.5, max=4)
    world.define_layer('vector', dtype='float32', shape=(2,), default=(1, 2))
    world.define_layer('sentinel', dtype='uint64', default=0)
    world.layers['sentinel'].data[:] = np.arange(18 * 12, dtype=np.uint64).reshape(12, 18) + np.uint64(2**63 + 73)
    # Explicit allocator fixture: references must retain every bit above 2**53.
    generation = 2**25 + 7
    world._alloc = EntityAllocator.from_dict({'generations': [generation], 'alive': [False], 'free': [0]})
    target = world.spawn(Position(14.5, 9.5), Appearance((130, 170, 235), 2), name='Large generation target')
    first = world.spawn(Position(3.25, 4.5), Appearance((230, 160, 45), 2), Energy(12, 50),
                        Brain.of('go_to', x=10.5, y=6.5, retry=20),
                        NativeInspectorData(7., {'owner': ['first']}, target), name='First organism')
    second = world.spawn(Position(7.75, 5.25), Appearance((210, 190, 80), 3), Energy(28, 50),
                         Brain.of('random_walk', step=0),
                         NativeInspectorData(9., {'owner': ['second']}, 0), name='Second organism')
    hole = world.spawn()
    world.despawn(hole)
    policy = world.get(first, Brain).get_policy()
    policy.state, policy._retry_at = 'no_path', 99
    world.rng.random(13)
    return world, {'first': first, 'second': second, 'target': target,
                   'stale_target': (generation - 1) << 32, 'data_component': 'NativeInspectorData'}


class NativeInspectorProbe:
    """Shared actual-X11 input and exact state helpers for supplemental flows."""

    def __init__(self, output):
        import PySide6
        from PySide6.QtCore import QSettings
        from simworld.editor import EditorSession
        from simworld.editor.gui_qt import DesktopApp

        self.output = Path(output).resolve()
        self.output.mkdir(parents=True, exist_ok=True)
        self.world, self.ids = build_fixture()
        self.session = EditorSession(self.world)
        self.app = DesktopApp(self.session, settings=QSettings(str(self.output / 'settings.ini'), QSettings.Format.IniFormat))
        self.app.main.resize(1180, 850)
        self.app.main.move(10, 10)
        self.app.main.show()
        self.entities = self.app.open_window('Entities')
        self.entities.resize(1120, 900)
        self.entities.move(80, 40)
        self.components = self.app.open_window('Components')
        self.systems = self.app.open_window('Systems')
        self.app.timer.start()
        self.report = {'result': 'FAIL', 'checks': {}, 'images': {}, 'Qt': PySide6.__version__,
                       'scope': 'Supplemental EV2-064–073 native batch checks; EV2-077 phase gate not claimed',
                       'input': 'xdotool native X11 pointer, keyboard and focus; QTest waits only',
                       'fixture_setup': 'Static instances, registered data/functions/policy and a full-width generational entity reference',
                       'physical_dual_monitor': 'NOT RUN', 'mixed_dpi': 'NOT RUN',
                       'Wayland_Windows_macOS': 'NOT RUN'}

    def tool(self, *args):
        result = subprocess.run(['xdotool', *map(str, args)], capture_output=True, text=True, timeout=6)
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    @staticmethod
    def settle():
        from PySide6.QtTest import QTest
        QTest.qWait(90)

    def focus(self, window):
        self.tool('windowraise', int(window.winId()))
        self.tool('windowfocus', int(window.winId()))
        self.settle()

    def key(self, keys):
        self.tool('key', keys)
        self.settle()

    def click_point(self, point):
        from PySide6.QtTest import QTest
        self.tool('mousemove', point.x(), point.y())
        self.tool('mousedown', 1)
        QTest.qWait(25)
        self.tool('mouseup', 1)
        self.settle()

    def click(self, widget):
        from PySide6.QtWidgets import QApplication
        self.focus(widget.window())
        assert widget.isVisible() and widget.isEnabled(), type(widget).__name__
        point = widget.mapToGlobal(widget.rect().center())
        under = QApplication.widgetAt(point)
        self.report['last_click'] = {'target': type(widget).__name__, 'under': type(under).__name__ if under else None,
                                     'point': [point.x(), point.y()]}
        self.click_point(point)

    def text(self, widget, value, *, enter=False):
        self.click(widget)
        self.tool('key', 'ctrl+a')
        self.tool('type', '--clearmodifiers', '--delay', 2, '--', str(value))
        self.tool('key', 'Return' if enter else 'Tab')
        self.settle()

    def plain_text(self, widget, value):
        self.click(widget)
        self.tool('key', 'ctrl+a')
        self.tool('type', '--clearmodifiers', '--delay', 2, '--', str(value))
        self.settle()

    def combo(self, widget, index):
        self.click(widget)
        self.tool('key', 'Home')
        for _ in range(index):
            self.tool('key', 'Down')
        self.tool('key', 'Return')
        self.settle()
        assert widget.currentIndex() == index

    def toggle(self, widget):
        from PySide6.QtCore import QPoint
        self.focus(widget.window())
        before = widget.isChecked()
        self.click_point(widget.mapToGlobal(QPoint(8, widget.height() // 2)))
        assert widget.isChecked() != before

    def toolbar(self, name):
        self.click(self.app.toolbar.widgetForAction(self.app.actions[name]))

    def viewport_focus(self):
        self.focus(self.app.main)
        point = self.app.viewport.mapToGlobal(self.app.viewport.rect().center())
        self.tool('mousemove', point.x(), point.y())
        # A stationary middle click never selects, paints or places an entity.
        self.tool('click', 2)
        self.settle()

    def data_state(self):
        from simworld.editor import store_order, world_fingerprint
        world = self.world
        return (world_fingerprint(world),
                tuple((name, layer.data.dtype.str, layer.data.shape, layer.data.tobytes())
                      for name, layer in world.layers.items()),
                deepcopy(world._alloc.to_dict()), store_order(world), deepcopy(world.rng.bit_generator.state))

    def history_state(self):
        return self.session.history.token, len(self.session.history)

    def exact_state(self):
        history = self.session.history
        return (self.data_state(), self.history_state(), tuple(map(id, history._undo)),
                tuple(map(id, history._redo)), tuple(self.session.selection), self.session.dirty)

    def one_edit(self, before, history, label=None):
        assert not self.app.last_error, self.app.last_error
        assert len(self.session.history) == history[1] + 1
        if label is not None:
            assert self.session.history.undo_label == label
        after = self.data_state()
        assert after != before
        self.viewport_focus()
        self.key('ctrl+z')
        assert self.data_state() == before and self.history_state() == history, 'Undo did not restore exact data/order/RNG'
        self.key('ctrl+shift+z')
        assert self.data_state() == after, 'Redo did not reproduce the edit'
        self.key('ctrl+z')
        assert self.data_state() == before and self.history_state() == history

    def save_image(self, name, widget=None):
        path = self.output / (name + '.png')
        assert (self.entities if widget is None else widget).grab().save(str(path))
        self.report['images'][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()

    def select_entity(self, entity, *, additive=False):
        from PySide6.QtCore import Qt
        self.focus(self.entities)
        if self.entities.search.text():
            self.text(self.entities.search, '')
        item = next(self.entities.tree.topLevelItem(index) for index in range(self.entities.tree.topLevelItemCount())
                    if int(self.entities.tree.topLevelItem(index).data(0, Qt.ItemDataRole.UserRole)) == entity)
        point = self.entities.tree.viewport().mapToGlobal(self.entities.tree.visualItemRect(item).center())
        if additive:
            self.tool('keydown', 'Control_L')
        self.click_point(point)
        if additive:
            self.tool('keyup', 'Control_L')
        assert self.session.primary == entity

    def field_row(self, component, name):
        self.text(self.entities.field_search, component + '.' + name)
        row = self.entities.form.rows[f'entity.{self.session.primary}.{component}.{name}']
        assert row.isVisible()
        return row

    def choose_component(self, name):
        index = self.entities.components.findText(name)
        assert index >= 0, name
        self.combo(self.entities.components, index)

    def modal_workflow(self, trigger, expected, handler):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication
        previous_modal = QApplication.activeModalWidget()
        errors, handled = [], [False]
        timer, watchdog = QTimer(), QTimer()
        timer.setSingleShot(True)
        watchdog.setSingleShot(True)

        def abort(error):
            errors.append(error)
            timer.stop()
            modal = QApplication.activeModalWidget()
            if modal is not None:
                modal.reject()

        def advance():
            modal = QApplication.activeModalWidget()
            if not isinstance(modal, expected):
                timer.start(70)
                return
            handled[0] = True
            try:
                handler(modal)
            except Exception:
                abort(traceback.format_exc())

        timer.timeout.connect(advance)
        watchdog.timeout.connect(lambda: abort('Native inspector modal workflow timed out'))
        timer.start(160)
        watchdog.start(45000)
        try:
            trigger()
            assert handled[0], 'Expected inspector dialog did not open'
            assert not errors, '\n'.join(errors)
            assert QApplication.activeModalWidget() is previous_modal
        finally:
            timer.stop()
            watchdog.stop()

    def run_instance_flows(self):
        from simworld import Brain
        from simworld.editor.gui_component_clipboard import ComponentPasteDialog
        from simworld.editor.gui_entity_reference import EntityReferenceDialog
        from simworld.editor.gui_multi_fields import MultiFieldDialog
        from PySide6.QtCore import Qt

        first, second, target = (self.ids[name] for name in ('first', 'second', 'target'))
        component = self.ids['data_component']
        # Reserve useful space for instance controls through the actual splitter.
        self.focus(self.entities)
        handle = self.entities.workspace_splitter.handle(1)
        point = handle.mapToGlobal(handle.rect().center())
        self.tool('mousemove', point.x(), point.y())
        self.tool('mousedown', 1)
        self.tool('mousemove', point.x(), point.y() - 280)
        self.tool('mouseup', 1)
        self.settle()
        self.select_entity(first)
        before, history = self.data_state(), self.history_state()
        assert tuple(self.entities.form.group_headers)[:3] == ('Position', 'Appearance', 'Brain')
        row = self.field_row(component, 'value')
        assert 'min 0' in row.hint.text() and 'max 100' in row.hint.text()
        self.text(row.input, '-1')
        assert row.pending and row.error.isVisible() and row.input.text() == '-1'
        self.click(row.apply)
        assert self.data_state() == before and self.history_state() == history
        assert row.pending and row.input.text() == '-1' and row.error.text()
        self.save_image('instance-inline-validation')
        self.text(row.input, '17.25', enter=True)
        assert self.world.get(first, component).value == 17.25 and not row.pending
        self.one_edit(before, history)
        self.select_entity(first)
        self.choose_component(component)
        before = self.exact_state()
        self.click(self.entities.open_type_button)
        assert self.components.isVisible() and self.components.catalog.currentItem().text(0) == component
        assert self.exact_state() == before
        self.report['checks']['physical_instance_search_inline_validation_open_type_and_exact_undo'] = 'PASS'

        self.select_entity(first)
        row = self.field_row(component, 'value')
        before, history = self.data_state(), self.history_state()
        self.click(row.reset_button)
        assert self.world.get(first, component).value == 2
        self.one_edit(before, history)
        self.select_entity(first)
        self.choose_component(component)
        before, history = self.data_state(), self.history_state()
        self.click(self.entities.reset_component_button)
        data = self.world.get(first, component)
        assert data.value == 2 and data.notes == {} and data.target == 0
        assert self.world.get(second, component).notes == {'owner': ['second']}
        self.one_edit(before, history)
        self.report['checks']['physical_field_and_component_reset_use_defaults_and_exact_undo'] = 'PASS'

        self.select_entity(first)
        self.select_entity(second, additive=True)
        self.text(self.entities.field_search, component + '.value')
        assert set(self.session.selection) == {first, second}
        index = next(index for index in range(self.entities.multi_fields.rowCount())
                     if self.entities.multi_fields.item(index, 0).text() == component + '.value')
        assert self.entities.multi_fields.item(index, 1).text() == '<mixed>'
        assert 'Only shared fields' in self.entities.selection_note.text()
        before, history = self.data_state(), self.history_state()

        def edit_all(dialog):
            assert not dialog.input.text() and 'Mixed' in dialog.input.placeholderText()
            self.text(dialog.input, '-5')
            self.click(dialog.apply_button)
            assert dialog.error.text() and self.data_state() == before and self.history_state() == history
            self.text(dialog.input, '26.5')
            self.save_image('multi-field-edit', dialog)
            self.click(dialog.apply_button)

        self.modal_workflow(lambda: self.click(self.entities.multi_fields.cellWidget(index, 2)), MultiFieldDialog, edit_all)
        assert all(self.world.get(entity, component).value == 26.5 for entity in (first, second))
        self.one_edit(before, history)
        self.report['checks']['physical_mixed_selection_invalid_then_atomic_common_field_edit_exact_undo'] = 'PASS'

        self.select_entity(first)
        self.choose_component(component)
        before, history = self.data_state(), self.history_state()
        self.click(self.entities.copy_component_button)
        assert self.data_state() == before and self.history_state() == history
        clipboard = self.app.qt.clipboard().text()
        assert component in clipboard and 'policy' not in clipboard
        self.select_entity(second)
        self.choose_component(component)
        before, history = self.data_state(), self.history_state()

        def paste(dialog):
            assert dialog.reference_policy.currentData() == 'clear'
            assert dialog.apply_button.isEnabled() and not dialog.error.text()
            self.save_image('component-paste-review', dialog)
            self.click(dialog.apply_button)

        self.modal_workflow(lambda: self.click(self.entities.paste_component_button), ComponentPasteDialog, paste)
        source, destination = self.world.get(first, component), self.world.get(second, component)
        assert destination.value == source.value and destination.notes == source.notes and destination.target == 0
        assert destination.notes is not source.notes
        self.one_edit(before, history)
        # The same physical clipboard must reject an incompatible component.
        self.select_entity(second)
        self.choose_component('Appearance')
        before = self.exact_state()

        def wrong_type(dialog):
            assert not dialog.apply_button.isEnabled() and dialog.error.text()
            self.click(dialog.cancel_button)

        self.modal_workflow(lambda: self.click(self.entities.paste_component_button), ComponentPasteDialog, wrong_type)
        assert self.exact_state() == before
        self.report['checks']['physical_component_copy_paste_review_reference_policy_wrong_type_and_exact_undo'] = 'PASS'

        self.select_entity(second)
        row = self.field_row(component, 'target')
        before, history = self.data_state(), self.history_state()

        def choose_reference(dialog):
            self.text(dialog.search, str(target))
            matches = [dialog.targets.topLevelItem(index) for index in range(dialog.targets.topLevelItemCount())
                       if int(dialog.targets.topLevelItem(index).data(0, Qt.ItemDataRole.UserRole)) == target]
            assert len(matches) == 1
            item = matches[0]
            point = dialog.targets.viewport().mapToGlobal(dialog.targets.visualItemRect(item).center())
            self.click_point(point)
            assert dialog.apply_button.isEnabled()
            self.save_image('full-width-reference-choice', dialog)
            self.click(dialog.apply_button)

        self.modal_workflow(lambda: self.click(row.reference_button), EntityReferenceDialog, choose_reference)
        assert self.world.get(second, component).target == target > 2**53
        assert row.input.text() == str(target) and str(target) in row.reference_status.text()
        committed = self.data_state(), self.history_state()
        self.click(row.frame_reference_button)
        position = self.world.get(target, 'Position')
        assert (self.session.viewport.camera.cx, self.session.viewport.camera.cy) == (position.x, position.y)
        assert (self.data_state(), self.history_state()) == committed
        self.one_edit(before, history)
        self.select_entity(second)
        row = self.field_row(component, 'target')
        before = self.exact_state()
        self.text(row.input, str(self.ids['stale_target']), enter=True)
        assert row.input.text() == str(self.ids['stale_target']) and row.error.text()
        assert self.exact_state() == before
        self.click(row.discard_button)
        assert not row.pending
        self.report['checks']['physical_full_width_reference_search_frame_and_stale_rejection'] = 'PASS'

        # Behavioral state is not included in fingerprints: assert it explicitly.
        assert self.world.get(first, Brain).get_policy()._retry_at == 99

    def run_flows(self):
        self.run_instance_flows()
        if '--instance-only' in sys.argv:
            self.report['scope'] = 'Intermediate supplemental EV2-064–070 probe; EV2-071–073 not exercised'
            return
        self.run_policy_flow()
        if '--typed-only' in sys.argv:
            self.report['scope'] = 'Intermediate supplemental EV2-064–072 probe; EV2-073 not exercised'
            return
        self.run_rule_condition_flow()

    def run_policy_flow(self):
        from math import hypot
        from simworld import Brain, Position
        from simworld.editor.gui_brain_config import BrainConfigDialog

        first = self.ids['first']
        self.select_entity(first)
        before = self.exact_state()

        def browse_and_cancel(dialog):
            self.combo(dialog.kind, dialog.kind.findText('native_inspector_custom'))
            assert dialog.advanced_toggle.isChecked() and not dialog.advanced_toggle.isEnabled()
            assert 'Advanced fallback' in dialog.explanation.text()
            assert self.exact_state() == before
            self.combo(dialog.kind, dialog.kind.findText('callable'))
            choice = dialog.controls['fn']
            self.combo(choice, choice.findData('native_inspector_rest'))
            assert dialog.current_params() == {'fn': 'native_inspector_rest'}
            assert self.exact_state() == before
            self.click(dialog.cancel_button)

        self.modal_workflow(lambda: self.click(self.entities.configure_brain_button), BrainConfigDialog, browse_and_cancel)
        assert self.exact_state() == before
        assert self.world.get(first, Brain).policy._retry_at == 99

        for kind in ('random_walk', 'seek_field', 'go_to'):
            self.select_entity(first)
            before, history = self.data_state(), self.history_state()

            def configure(dialog):
                self.combo(dialog.kind, dialog.kind.findText(kind))
                assert not dialog.advanced_toggle.isChecked()
                if kind == 'random_walk':
                    assert dialog.automatic_step.isChecked()
                    self.toggle(dialog.automatic_step)
                    self.text(dialog.controls['step'], '.5')
                elif kind == 'seek_field':
                    fields = dialog.controls['field']
                    assert fields.findData('food') >= 0 and fields.findData('vector') < 0
                    self.combo(fields, fields.findData('food'))
                    self.text(dialog.controls['radius'], '2')
                    self.text(dialog.controls['bite'], '.8')
                    self.toggle(dialog.controls['avoid_impassable'])
                    assert dialog.controls['eat'].isChecked()
                else:
                    self.text(dialog.controls['x'], '6.5')
                    self.text(dialog.controls['y'], '4.5')
                    self.text(dialog.controls['retry'], '2.5')
                    self.click(dialog.apply_button)
                    assert dialog.error.text() and self.data_state() == before and self.history_state() == history
                    self.text(dialog.controls['retry'], '7')
                    self.text(dialog.controls['arrive'], '.2')
                self.save_image('typed-brain-' + kind, dialog)
                assert self.data_state() == before and self.history_state() == history
                self.click(dialog.apply_button)

            self.modal_workflow(lambda: self.click(self.entities.configure_brain_button), BrainConfigDialog, configure)
            configuration = self.world.get(first, Brain)
            assert configuration.kind == kind and configuration.policy is None
            authored = self.data_state(), self.history_state()
            origin = self.world.get(first, Position)
            origin_xy = origin.x, origin.y
            food_before = self.world.layers['food'].data.tobytes()
            self.toolbar('step')
            assert self.session.mode == 'paused'
            configuration = self.world.get(first, Brain)
            assert configuration.policy is not None
            if kind == 'random_walk':
                moved = self.world.get(first, Position)
                assert abs(hypot(moved.x - origin_xy[0], moved.y - origin_xy[1]) - .5) < 1e-12
                assert configuration.policy.step == .5
            elif kind == 'seek_field':
                assert configuration.policy.field == 'food' and not configuration.policy.avoid_impassable
                assert self.world.layers['food'].data.tobytes() != food_before
            else:
                assert configuration.policy.retry == 7 and configuration.policy.state == 'moving'
                assert self.world.get(first, Position).x > origin_xy[0]
            self.toolbar('stop')
            assert self.session.mode == 'edit' and (self.data_state(), self.history_state()) == authored
            self.one_edit(before, history)
            restored = self.world.get(first, Brain).policy
            assert restored is not None and restored._retry_at == 99 and restored.state == 'no_path'
        self.report['checks']['physical_typed_brains_choices_validation_decisions_stop_and_runtime_cache_undo'] = 'PASS'

    def run_rule_condition_flow(self):
        from PySide6.QtCore import QPoint
        from simworld import Brain, Position
        from simworld.editor.gui_brain_config import BrainConfigDialog
        from simworld.editor.gui_rule_conditions import RuleConditionsDialog

        first = self.ids['first']
        self.select_entity(first)
        before, history = self.data_state(), self.history_state()
        existing_actions = [{'action': 'move', 'dx': .25}, {'action': 'move', 'dx': 0}]
        initial = {'rules': [
            {'when': "Energy.value > 100 and terrain == 'wet and cold'", 'do': existing_actions[0],
             'label': 'Existing action retained'},
            {'when': None, 'do': existing_actions[1]},
        ], 'aliases': None}
        unsupported = deepcopy(initial)
        unsupported['rules'][1]['when'] = 'x > 1 or x < 0'
        desired = {}

        def configure(parent):
            self.combo(parent.kind, parent.kind.findText('rule'))
            self.toggle(parent.advanced_toggle)
            assert parent.advanced.isVisible() and parent.rule_conditions_button.isVisible()
            # Existing action data is established through the explicit Advanced
            # route. This probe does not claim the later EV2-074 action forms.
            self.plain_text(parent.advanced, json.dumps(unsupported))

            def inspect_unsupported(child):
                item = child.rules.item(1)
                point = child.rules.viewport().mapToGlobal(child.rules.visualItemRect(item).center())
                self.click_point(point)
                assert not child.conditions.isEnabled() and 'Advanced expression' in child.summary.text()
                assert child.advanced.isReadOnly() and 'x > 1 or x < 0' in child.advanced.toPlainText()
                assert child.draft_params == unsupported
                self.save_image('rule-unsupported-advanced', child)
                self.click(child.cancel_button)

            self.modal_workflow(lambda: self.click(parent.rule_conditions_button), RuleConditionsDialog, inspect_unsupported)
            assert parent.current_params() == unsupported
            assert self.data_state() == before and self.history_state() == history
            self.plain_text(parent.advanced, json.dumps(initial))

            def edit_conditions(child):
                assert child.conditions.rowCount() == 2 and child.conditions.isEnabled()
                self.text(child.conditions.cellWidget(0, 0).lineEdit(), 'Energy.value')
                self.combo(child.conditions.cellWidget(0, 1), 0)  # <
                self.text(child.conditions.cellWidget(0, 2).lineEdit(), '20')
                self.text(child.conditions.cellWidget(1, 0).lineEdit(), 'terrain')
                self.text(child.conditions.cellWidget(1, 2).lineEdit(), "'land'")
                assert not child.error.text(), child.error.text()
                # Select the second row through its real row header before Up.
                header = child.conditions.verticalHeader()
                y = header.sectionViewportPosition(1) + header.sectionSize(1) // 2
                self.click_point(header.viewport().mapToGlobal(QPoint(header.width() // 2, y)))
                assert child.conditions.currentRow() == 1
                self.click(child.up_button)
                assert child.conditions.cellWidget(0, 0).currentText() == 'terrain'
                assert child.conditions.cellWidget(1, 0).currentText() == 'Energy.value'
                assert "terrain equals 'land'" in child.summary.text()
                assert 'Energy.value is less than 20' in child.summary.text()
                assert self.data_state() == before and self.history_state() == history
                self.save_image('structured-rule-conditions', child)
                self.click(child.apply_button)

            self.modal_workflow(lambda: self.click(parent.rule_conditions_button), RuleConditionsDialog, edit_conditions)
            desired.update(parent.current_params())
            assert desired['rules'][0]['when'] == [
                {'lhs': 'terrain', 'op': '==', 'rhs': "'land'"},
                {'lhs': 'Energy.value', 'op': '<', 'rhs': '20'},
            ]
            assert [rule['do'] for rule in desired['rules']] == existing_actions
            assert desired['rules'][0]['label'] == initial['rules'][0]['label']
            assert desired['rules'][1] == initial['rules'][1]
            assert self.data_state() == before and self.history_state() == history
            self.save_image('rule-parent-draft-before-apply', parent)
            self.click(parent.apply_button)

        self.modal_workflow(lambda: self.click(self.entities.configure_brain_button), BrainConfigDialog, configure)
        configuration = self.world.get(first, Brain)
        assert configuration.kind == 'rule' and configuration.params == desired and configuration.policy is None
        authored = self.data_state(), self.history_state()
        origin = self.world.get(first, Position).x
        self.toolbar('step')
        assert self.session.mode == 'paused'
        assert self.world.get(first, Position).x == origin + .25
        assert self.world.get(first, Brain).policy is not None
        self.toolbar('stop')
        assert self.session.mode == 'edit' and (self.data_state(), self.history_state()) == authored
        self.one_edit(before, history)
        restored = self.world.get(first, Brain).policy
        assert restored is not None and restored._retry_at == 99
        self.report['checks']['physical_structured_conditions_advanced_cancel_order_draft_apply_decision_and_exact_undo'] = 'PASS'

    def exercise(self):
        try:
            assert self.app.qt.platformName() == 'xcb'
            self.report['platform'] = self.app.qt.platformName()
            self.report['screens'] = [{'width': s.geometry().width(), 'height': s.geometry().height(),
                                       'DPR': s.devicePixelRatio()} for s in self.app.qt.screens()]
            self.run_flows()
            assert self.report['checks'], 'No physical inspector flows were exercised'
            self.report['result'] = 'PASS'
        except Exception:
            self.report['error'] = traceback.format_exc()
        finally:
            self.tool('mouseup', 1)
            self.tool('keyup', 'Shift_L')
            self.tool('keyup', 'Control_L')
            self.save_image('final-inspector')
            (self.output / 'result.json').write_text(json.dumps(self.report, indent=2) + '\n')
            print('SIMWORLD_INSPECTOR_BATCH_RESULT=' + json.dumps(self.report), flush=True)
            self.app.shutdown()
            self.app.qt.exit(0 if self.report['result'] == 'PASS' else 1)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == '--fixture-only':
        from simworld import Brain
        world, ids = build_fixture()
        assert ids['target'] > 2**53 and world.is_alive(ids['target'])
        assert not world.is_alive(ids['stale_target'])
        assert world.get(ids['first'], Brain).get_policy()._retry_at == 99
        assert world.layers['sentinel'].data.dtype == np.uint64
        print('Inspector fixtures valid; no native editing flows run.')
        return 0
    check_display()
    os.environ['QT_QPA_PLATFORM'] = 'xcb'
    from PySide6.QtCore import QTimer
    probe = NativeInspectorProbe(sys.argv[1])
    QTimer.singleShot(300, probe.exercise)
    return probe.app.qt.exec()


if __name__ == '__main__':
    raise SystemExit(main())
