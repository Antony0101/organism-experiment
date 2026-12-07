"""EV2-077 acceptance: actual X11 input across the completed inspector phase.

Static fixtures and deliberately external plugin-file changes are setup. Editing
actions enter through xdotool. Qt supplies observations, geometry and waits only.
The earlier supplemental runner retains its original scope and is rerun here.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop_native_runner import check_display
from inspector_batch_native_runner import NativeInspectorProbe

PLUGIN = '''from simworld import component, system
@component
class PhasePluginData:
    value: float = 1.
@system(name='phase_plugin_system')
def phase_plugin_system(world):
    world.resources['phase_plugin_runs'] = world.resources.get('phase_plugin_runs', 0) + 1
'''


def ordered(value):
    if isinstance(value, dict):
        return [(key, ordered(item)) for key, item in value.items()]
    if isinstance(value, (list, tuple)):
        return type(value).__name__, [ordered(item) for item in value]
    return value


class InspectorPhaseProbe(NativeInspectorProbe):
    def __init__(self, output):
        super().__init__(output)
        from simworld import component, prop
        from simworld.components import Parent
        from simworld.editor import ComponentSchema, FieldSchema
        from simworld.editor.project import ProjectManager
        from simworld.registry import COMPONENTS

        # Static fixture construction precedes every claimed editing action.
        @component
        class PhaseWidgetData:
            count: int = prop(2, min=0, max=20)
            active: bool = False
            title: str = 'alpha'
            mode: str = prop('idle', choices=['idle', 'run'])
            vector: tuple = prop((1., 2.), widget='vec2')
            tint: tuple = prop((20, 40, 60), widget='color')

        for name in ('first', 'second'):
            self.world.add(self.ids[name], PhaseWidgetData())
        self.cycle_parent = self.world.spawn(Parent(0), name='Parent cycle root')
        self.cycle_child = self.world.spawn(Parent(self.cycle_parent), name='Parent cycle child')
        for schema in (
            ComponentSchema('PhaseBefore'),
            ComponentSchema('PhaseMigrationData', [FieldSchema('value', 'float', 3),
                                                  FieldSchema('removed', 'str', 'old')]),
            ComponentSchema('PhaseAfter'),
            ComponentSchema('PhaseFileData', [FieldSchema('value', 'int', 2)]),
        ):
            self.session.schemas.define(schema)
        cls = COMPONENTS.get('PhaseMigrationData').cls
        self.migration_ids = [self.world.spawn(cls(8, 'first'), name='Migration first'),
                              self.world.spawn(cls(2, 'second'), name='Migration second')]
        store = self.world._stores['PhaseMigrationData']
        entries = list(store.items())
        store.clear()
        store.update(reversed(entries))
        self.world.define_prefab('phase_before', {'Appearance': {}})
        self.world.define_prefab('phase_explicit', {'Appearance': {'size': 2},
                                                   'PhaseMigrationData': {'removed': 'prefab', 'value': 9}})
        self.world.define_prefab('phase_implicit', {'PhaseMigrationData': {}})
        self.world.define_prefab('phase_after', {'Appearance': {'size': 4}})
        project = ProjectManager.create(Path(tempfile.mkdtemp(prefix='fixture-project-', dir=self.output)))
        self.source_path = project.new_plugin_file('phase_owned', PLUGIN)
        self.session.project = project
        project.load_plugins(self.world)
        self.plugin_entity = self.world.spawn(COMPONENTS.get('PhasePluginData').cls(7), name='Python owned organism')
        self.file_prefab = project.save_prefab('phase_persisted', {'PhaseFileData': {'value': 6}})
        self.file_bytes = self.file_prefab.read_bytes()
        self.session.history.clear()
        self.session._clean_token = self.session.history.token
        self.session._misc_dirty = False
        self.app.refresh()
        self.report['scope'] = 'EV2-077 completed inspector phase acceptance: EV2-064–076'
        self.report['fixture_setup'] += '; typed ordinary fields; ordered migration usages/prefabs; project plugin and persisted prefab'
        self.report['external_source_changes'] = 'Fixture writes simulate an external editor; no Python-source authoring UI is claimed.'
        self.report['project_file_migrations'] = 'Persisted project prefab usages reject migration; no automatic disk rewrite is supported.'

    def focus(self, window):
        super().focus(window)
        # Native sizing/movement makes controls reachable on this one-screen fixture.
        geometry = window.frameGeometry()
        if geometry.x() < 0 or geometry.y() < 0 or geometry.right() >= 1800 or geometry.bottom() >= 1000:
            self.tool('windowmove', int(window.winId()), 25, 25)
            if geometry.width() > 1740 or geometry.height() > 940:
                self.tool('windowsize', int(window.winId()), min(geometry.width(), 1740), min(geometry.height(), 940))
            self.settle()

    def reveal(self, widget):
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QAbstractScrollArea
        parent = widget.parentWidget()
        while parent is not None:
            if isinstance(parent, QAbstractScrollArea) and widget is not parent.viewport():
                for _ in range(45):
                    point = widget.mapTo(parent.viewport(), widget.rect().center())
                    if parent.viewport().rect().adjusted(2, 2, -2, -2).contains(point):
                        break
                    direction = 4 if point.y() < 2 else 5
                    self.tool('mousemove', *self.xy(parent.viewport().mapToGlobal(parent.viewport().rect().center())))
                    self.tool('click', '--repeat', 2, '--delay', 10, direction)
                    self.settle()
                assert parent.viewport().rect().contains(widget.mapTo(parent.viewport(), widget.rect().center())), (
                    'Physical scroll did not reveal', widget.objectName())
            parent = parent.parentWidget()

    @staticmethod
    def xy(point):
        return point.x(), point.y()

    def click(self, widget):
        from PySide6.QtWidgets import QApplication
        self.focus(widget.window())
        self.reveal(widget)
        assert widget.isVisible() and widget.isEnabled(), (type(widget).__name__, widget.objectName())
        point = widget.mapToGlobal(widget.rect().center())
        under = QApplication.widgetAt(point)
        assert under is widget or (under is not None and widget.isAncestorOf(under)), (
            'Physical target is clipped/covered', widget.objectName(), type(under).__name__ if under else None,
            point.x(), point.y())
        self.report['last_click'] = {'target': type(widget).__name__, 'name': widget.objectName(),
                                     'under': type(under).__name__, 'point': list(self.xy(point))}
        self.click_point(point)

    def text(self, widget, value, *, enter=False):
        self.click(widget)
        assert widget.hasFocus(), ('Physical text focus failed', widget.objectName())
        self.tool('key', 'ctrl+a')
        self.tool('type', '--clearmodifiers', '--delay', 2, '--', str(value))
        self.tool('key', 'Return' if enter else 'Tab')
        self.settle()

    def plain_text(self, widget, value):
        self.click(widget)
        assert widget.hasFocus(), ('Physical text focus failed', widget.objectName())
        self.tool('key', 'ctrl+a')
        self.tool('type', '--clearmodifiers', '--delay', 2, '--', str(value))
        self.settle()

    def choose_tree(self, tree, name, column=0):
        self.focus(tree.window())
        self.click(tree.viewport())
        self.tool('key', 'Home')
        self.settle()
        for _ in range(tree.topLevelItemCount() + 1):
            item = tree.currentItem()
            if item is not None and item.text(column) == name:
                return item
            self.tool('key', 'Down')
            self.settle()
        raise AssertionError('Tree target unavailable: ' + name)

    def select_entity(self, entity, *, additive=False):
        from PySide6.QtCore import Qt
        self.focus(self.entities)
        if self.entities.search.text():
            self.text(self.entities.search, '')
        tree = self.entities.tree
        item = next(tree.topLevelItem(index) for index in range(tree.topLevelItemCount())
                    if int(tree.topLevelItem(index).data(0, Qt.ItemDataRole.UserRole)) == entity)
        for _ in range(35):
            point = tree.visualItemRect(item).center()
            if tree.viewport().rect().contains(point):
                break
            self.tool('mousemove', *self.xy(tree.viewport().mapToGlobal(tree.viewport().rect().center())))
            self.tool('click', '--repeat', 2, '--delay', 10, 4 if point.y() < 0 else 5)
            self.settle()
        assert tree.viewport().rect().contains(point), 'Entity tree row is clipped'
        if additive:
            self.tool('keydown', 'Control_L')
        self.click_point(tree.viewport().mapToGlobal(point))
        if additive:
            self.tool('keyup', 'Control_L')
        assert self.session.primary == entity

    def list_item(self, widget, index):
        self.click(widget.viewport())
        self.tool('key', 'Home')
        for _ in range(index):
            self.tool('key', 'Down')
        self.settle()
        assert widget.currentRow() == index

    def button(self, parent, text):
        from PySide6.QtWidgets import QPushButton
        return next(button for button in parent.findChildren(QPushButton) if button.text() == text)

    def table_text(self, table, row, column, value):
        from PySide6.QtWidgets import QApplication, QLineEdit
        self.focus(table.window())
        # Target the actual cell. Escape outside an active delegate would close
        # this modeless dialog, so no synthetic editor reset is needed here.
        item = table.item(row, column)
        point = table.visualItemRect(item).center()
        assert table.viewport().rect().contains(point)
        self.click_point(table.viewport().mapToGlobal(point))
        self.tool('key', 'F2')
        self.settle()
        editor = QApplication.focusWidget()
        assert isinstance(editor, QLineEdit) and table.isAncestorOf(editor), type(editor).__name__
        self.tool('key', 'ctrl+a')
        self.tool('type', '--clearmodifiers', '--delay', 2, '--', str(value))
        self.tool('key', 'Tab')
        self.settle()
        assert table.item(row, column).text() == str(value)

    def migration_state(self):
        from simworld.registry import COMPONENTS
        return (self.data_state(), tuple((name, id(info)) for name, info in COMPONENTS.items()),
                (tuple(self.session.schemas.schemas), self.session.schemas.to_list()),
                tuple((name, tuple((entity, id(instance)) for entity, instance in store.items()))
                      for name, store in self.world._stores.items() if store),
                ordered(deepcopy(self.world._prefabs)), self.session.history.token)

    def schema_edit(self, name):
        self.choose_tree(self.components.catalog, name)
        self.click(self.components.edit_schema_button)
        dialog = self.components.draft
        assert dialog.isVisible() and not dialog.pending
        return dialog

    def migration_candidate(self, dialog):
        self.table_text(dialog.fields, 0, 2, '1')
        self.table_text(dialog.fields, 0, 4, '5')
        self.click(dialog.fields.viewport())
        self.tool('key', 'ctrl+Home', 'Down')
        self.click(self.button(dialog, 'Remove field'))
        self.click(self.button(dialog, 'Add field'))
        self.table_text(dialog.fields, 1, 0, 'added')
        types = dialog.fields.cellWidget(1, 1)
        self.combo(types, types.findText('int'))
        self.table_text(dialog.fields, 1, 2, '7')
        assert dialog.pending and dialog.read_schema().fields[1].name == 'added'

    def run_widget_flow(self):
        from simworld.components import Parent
        self.select_entity(self.ids['first'])
        cases = [('count', '3.5', '7', 7), ('active', 'maybe', 'true', True),
                 ('title', None, 'native title', 'native title'), ('mode', 'absent', 'run', 'run'),
                 ('vector', '[1]', '[3.5, -2]', (3.5, -2.)),
                 ('tint', '[1, 2]', '[90, 120, 150]', (90, 120, 150))]
        for name, invalid, valid, expected in cases:
            before, history = self.data_state(), self.history_state()
            row = self.field_row('PhaseWidgetData', name)
            if invalid is not None:
                self.text(row.input, invalid)
                self.click(row.apply)
                assert row.pending and row.error.text() and self.data_state() == before
                assert self.history_state() == history
            self.text(row.input, valid, enter=True)
            assert getattr(self.world.get(self.ids['first'], 'PhaseWidgetData'), name) == expected
            self.save_image('ordinary-' + name)
            self.one_edit(before, history)
        self.report['checks']['physical_ordinary_int_bool_text_choice_vec2_color_validation_exact_undo_redo'] = 'PASS'

        # The source hierarchy has a real child; making its root point back is a cycle.
        self.select_entity(self.cycle_parent)
        row = self.field_row('Parent', 'entity')
        before, history = self.data_state(), self.history_state()
        self.text(row.input, str(self.cycle_child))
        self.click(row.apply)
        assert row.error.text() and 'cycle' in row.error.text().lower()
        assert self.world.get(self.cycle_parent, Parent).entity == 0
        assert self.data_state() == before and self.history_state() == history
        self.save_image('parent-cycle-rejection')
        self.click(row.discard_button)
        self.report['checks']['physical_parent_cycle_rejection_changes_no_data_history_or_rng'] = 'PASS'

    def run_action_flow(self):
        from simworld import Brain, Position
        from simworld.editor.gui_brain_config import BrainConfigDialog
        from simworld.editor.gui_rule_actions import RuleActionsDialog
        self.select_entity(self.ids['first'])
        before, history = self.data_state(), self.history_state()
        desired = {}

        def outer(parent, commit):
            self.combo(parent.kind, parent.kind.findText('rule'))
            initial = deepcopy(parent.current_params())

            def cancel_child(child):
                self.combo(child.preset, child.preset.findText('Move right'))
                self.click(child.append_preset_button)
                assert child.rules.count() == 1
                self.click(child.cancel_button)

            self.modal_workflow(lambda: self.click(parent.rule_actions_button), RuleActionsDialog, cancel_child)
            assert parent.current_params() == initial and self.data_state() == before

            def actions(child):
                self.combo(child.preset, child.preset.findText('Move right'))
                self.click(child.append_preset_button)
                self.text(child.controls['dx'], 'invalid')
                self.click(child.apply_button)
                assert child.error.text() and self.data_state() == before and self.history_state() == history
                self.text(child.controls['dx'], '.375')
                self.click(child.add_action_button)
                self.combo(child.spec_type, child.spec_type.findText('Delegate policy'))
                self.combo(child.spec_kind, child.spec_kind.findText('go_to'))
                self.text(child.controls['x'], '6.5')
                self.text(child.controls['y'], '4.5')
                self.click(child.action_up_button)
                self.click(child.action_down_button)
                assert child.actions.count() == 2
                self.combo(child.preset, child.preset.findText('Idle'))
                self.click(child.append_preset_button)
                self.click(child.rule_up_button)
                self.click(child.rule_down_button)
                assert child.rules.count() == 2 and 'first matching' in child.findChildren(type(child.summary))[0].text()
                self.list_item(child.rules, 0)
                assert child.actions.count() == 2
                self.save_image('rule-actions-delegation-presets', child)
                assert self.data_state() == before and self.history_state() == history
                self.click(child.apply_button)

            self.modal_workflow(lambda: self.click(parent.rule_actions_button), RuleActionsDialog, actions)
            assert self.data_state() == before and self.history_state() == history
            desired.clear()
            desired.update(deepcopy(parent.current_params()))
            assert desired['rules'][0]['do'][0]['action'] == 'move'
            assert desired['rules'][0]['do'][1]['brain'] == 'go_to'
            assert desired['rules'][1]['do'] == []
            self.save_image('rule-actions-outer-draft', parent)
            self.click(parent.apply_button if commit else parent.cancel_button)

        self.modal_workflow(lambda: self.click(self.entities.configure_brain_button), BrainConfigDialog,
                            lambda parent: outer(parent, False))
        assert self.data_state() == before and self.history_state() == history
        self.modal_workflow(lambda: self.click(self.entities.configure_brain_button), BrainConfigDialog,
                            lambda parent: outer(parent, True))
        assert self.world.get(self.ids['first'], Brain).params == desired
        authored = self.data_state(), self.history_state()
        x = self.world.get(self.ids['first'], Position).x
        self.toolbar('step')
        assert self.session.mode == 'paused' and self.world.get(self.ids['first'], Position).x > x + .375
        assert self.world.get(self.ids['first'], Brain).policy._delegates
        self.toolbar('stop')
        assert (self.data_state(), self.history_state()) == authored
        self.one_edit(before, history)
        self.report['checks']['physical_rule_actions_delegation_presets_child_outer_cancel_apply_step_stop_exact_undo_redo'] = 'PASS'

    def run_migration_flow(self):
        from simworld.registry import COMPONENTS
        from PySide6.QtWidgets import QMessageBox
        name = 'PhaseMigrationData'
        before = self.migration_state()
        original_info = COMPONENTS.get(name)
        originals = dict(self.world._stores[name])
        dialog = self.schema_edit(name)
        self.migration_candidate(dialog)
        self.click(dialog.preview_button)
        text = dialog.migration_preview.toPlainText()
        assert all(word in text for word in ('phase_explicit', 'phase_implicit', 'removed', 'added', 'Omitted fields'))
        assert all(str(entity) in text for entity in self.migration_ids)
        assert self.migration_state() == before
        self.save_image('migration-preview-cancel', dialog)
        self.click(self.button(dialog, 'Cancel'))
        assert self.migration_state() == before
        dialog = self.schema_edit(name)
        self.migration_candidate(dialog)
        self.click(dialog.apply_button)
        assert dialog.review_plan is not None and self.migration_state() == before
        self.click(dialog.apply_button)
        assert not dialog.isVisible() and not self.app.last_error
        assert [self.world.get(entity, name).value for entity in self.migration_ids] == [1, 2]
        assert all(self.world.get(entity, name).added == 7 for entity in self.migration_ids)
        assert self.world.prefabs['phase_explicit'][name] == {'value': 1.}
        assert self.world.prefabs['phase_implicit'][name] == {}
        after = self.migration_state()
        self.viewport_focus()
        for _ in range(2):
            self.key('ctrl+z')
            assert self.migration_state() == before and COMPONENTS.get(name) is original_info
            assert all(self.world.get(entity, name) is instance for entity, instance in originals.items())
            self.key('ctrl+shift+z')
            assert self.migration_state() == after
        self.report['checks']['physical_migration_preview_cancel_review_apply_live_explicit_implicit_prefabs_exact_identity_order_undo_redo'] = 'PASS'

        # A valid modeless type draft survives a corresponding class replacement by Undo.
        dialog = self.schema_edit(name)
        self.text(dialog.doc, 'Retained schema draft')
        assert dialog.pending and dialog.apply_button.isEnabled()
        self.viewport_focus()
        self.key('ctrl+z')
        assert self.migration_state() == before
        assert dialog.pending and dialog.doc.text() == 'Retained schema draft'
        assert not dialog.apply_button.isEnabled() and not dialog.preview_button.isEnabled()
        assert self.app.main.conflict_button.isVisible()
        self.click(self.app.main.conflict_button)
        review = self.app._conflict_dialog
        assert name in review.text.toPlainText() and 'Retained schema draft' in review.text.toPlainText()
        self.save_image('schema-replacement-conflict', review)
        self.click(review.keep_button)
        assert dialog.pending and self.migration_state() == before
        self.click(self.app.main.conflict_button)
        self.click(self.app._conflict_dialog.discard_button)
        assert not dialog.pending and self.migration_state() == before
        self.report['checks']['physical_schema_draft_class_replacement_visible_conflict_keep_discard'] = 'PASS'

        self.choose_tree(self.components.catalog, name)
        def deletion_choice(box, accept):
            assert all(text in box.text() for text in ('phase_explicit', 'phase_implicit', str(self.migration_ids[0])))
            self.save_image('migration-delete-review', box)
            self.click(box.button(QMessageBox.StandardButton.Yes if accept else QMessageBox.StandardButton.Cancel))
        self.modal_workflow(lambda: self.click(self.components.delete_schema_button), QMessageBox,
                            lambda box: deletion_choice(box, False))
        assert self.migration_state() == before
        self.modal_workflow(lambda: self.click(self.components.delete_schema_button), QMessageBox,
                            lambda box: deletion_choice(box, True))
        assert name not in COMPONENTS and all(name not in prefab for prefab in self.world.prefabs.values())
        assert 'Appearance' in self.world.prefabs['phase_explicit']
        deleted = self.migration_state()
        self.viewport_focus()
        self.key('ctrl+z')
        assert self.migration_state() == before
        self.key('ctrl+shift+z')
        assert self.migration_state() == deleted
        self.key('ctrl+z')
        assert self.migration_state() == before
        self.report['checks']['physical_delete_type_review_cancel_apply_all_scene_usages_exact_identity_order_undo_redo'] = 'PASS'

        before = self.migration_state()
        dialog = self.schema_edit('PhaseFileData')
        self.table_text(dialog.fields, 0, 2, '4')
        self.click(dialog.preview_button)
        assert 'Persisted project prefab migration is unsupported' in dialog.migration_preview.toPlainText()
        assert dialog.review_plan is None and 'unsupported' in dialog.message.text().lower()
        self.click(dialog.apply_button)
        assert self.migration_state() == before and self.file_prefab.read_bytes() == self.file_bytes
        self.save_image('project-prefab-migration-rejected', dialog)
        self.click(self.button(dialog, 'Cancel'))
        self.report['checks']['physical_project_prefab_migration_rejection_preserves_disk_scene_and_history'] = 'PASS'

    def run_source_reload_flow(self):
        from simworld.editor.gui_source_activation import SourceActivationDialog
        from simworld.registry import COMPONENTS

        def activate_reviewed_disk(dialog):
            assert dialog.plan.path == self.source_path
            assert dialog.plan.disk_digest == hashlib.sha256(self.source_path.read_bytes()).hexdigest()
            assert dialog.saved_text.toPlainText() == self.source_path.read_text()
            self.click(dialog.reload_button)

        self.select_entity(self.plugin_entity)
        self.choose_component('PhasePluginData')
        assert COMPONENTS.get('PhasePluginData').cls.__module__ not in sys.modules
        before = self.exact_state()
        self.click(self.entities.component_source_button)
        viewer = self.app._source_dialog
        assert viewer.source_text.isReadOnly() and 'class PhasePluginData' in viewer.source_text.toPlainText()
        assert viewer.source_location.plugin == 'plugin:phase_owned'
        assert viewer.source_location.path == self.source_path.resolve()
        self.save_image('python-component-owned-source', viewer)
        self.click(viewer.owner_button)
        assert self.systems.plugins.currentText() == 'plugin:phase_owned'
        assert self.exact_state() == before and 'phase_plugin_runs' not in self.world.resources
        self.focus(viewer)
        self.key('Escape')
        self.report['checks']['physical_python_component_source_without_sys_modules_routes_owner_without_execution'] = 'PASS'

        instance = self.field_row('PhasePluginData', 'value')
        self.text(instance.input, '9')
        self.choose_tree(self.systems.tree, 'phase_plugin_system', 1)
        system = self.systems.form.rows['system.phase_plugin_system.order']
        self.text(system.input, '-5')
        assert instance.pending and system.pending and not instance.stale and not system.stale
        self.combo(self.systems.plugins, self.systems.plugins.findText('plugin:phase_owned'))
        before = self.exact_state()
        cls = COMPONENTS.get('PhasePluginData').cls
        self.source_path.write_text('This is invalid Python !!!\n', encoding='utf-8')
        self.modal_workflow(lambda: self.click(self.systems.reload_button),
                            SourceActivationDialog, activate_reviewed_disk)
        assert self.exact_state() == before and COMPONENTS.get('PhasePluginData').cls is cls
        assert instance.input.text() == '9' and system.input.text() == '-5'
        assert not instance.stale and not system.stale and instance.apply.isEnabled() and system.apply.isEnabled()
        assert 'invalid syntax' in self.systems.diagnostics.toPlainText()
        self.save_image('failed-reload-retains-valid-drafts', self.systems)
        self.report['checks']['physical_failed_plugin_reload_keeps_live_code_world_history_valid_drafts_and_diagnostics'] = 'PASS'

        self.source_path.write_text(PLUGIN.replace('    value: float = 1.', '    value: float = 1.\n    extra: float = 2.'), encoding='utf-8')
        self.modal_workflow(lambda: self.click(self.systems.reload_button),
                            SourceActivationDialog, activate_reviewed_disk)
        assert COMPONENTS.get('PhasePluginData').cls is not cls and self.world.get(self.plugin_entity, 'PhasePluginData').extra == 2
        assert instance.pending and system.pending and instance.stale and system.stale
        assert instance.input.text() == '9' and system.input.text() == '-5'
        assert not instance.apply.isEnabled() and not system.apply.isEnabled()
        assert not self.session.history.can_undo
        assert any('history' in entry.message.lower() for entry in self.session.log.entries())
        assert self.app.main.conflict_button.isVisible()
        before = self.data_state(), self.history_state()
        self.click(self.app.main.conflict_button)
        review = self.app._conflict_dialog
        assert instance.key in review.text.toPlainText() and system.key in review.text.toPlainText()
        self.save_image('plugin-instance-and-system-conflicts', review)
        self.click(review.keep_button)
        assert instance.pending and system.pending and (self.data_state(), self.history_state()) == before
        self.click(self.app.main.conflict_button)
        self.click(self.app._conflict_dialog.discard_button)
        assert not self.app.conflicting_drafts() and (self.data_state(), self.history_state()) == before
        self.toolbar('step')
        assert self.session.mode == 'paused' and self.world.resources['phase_plugin_runs'] == 1
        self.toolbar('stop')
        assert (self.data_state(), self.history_state()) == before
        self.report['checks']['physical_successful_plugin_reload_retains_visible_instance_system_conflicts_keep_discard_step_stop'] = 'PASS'

    def run_flows(self):
        if '--migration-only' in sys.argv:
            self.report['scope'] = 'Intermediate migration/source debugging probe; full EV2-077 gate is not claimed'
            self.run_migration_flow()
            self.run_source_reload_flow()
            return
        # These seven groups are rerun with physical input; their original report
        # continues to describe supplemental evidence only.
        super().run_flows()
        self.run_widget_flow()
        self.run_action_flow()
        self.run_migration_flow()
        self.run_source_reload_flow()

    def exercise(self):
        try:
            assert self.app.qt.platformName() == 'xcb'
            self.report['platform'] = self.app.qt.platformName()
            self.report['screens'] = [{'width': screen.geometry().width(), 'height': screen.geometry().height(),
                                       'DPR': screen.devicePixelRatio()} for screen in self.app.qt.screens()]
            assert self.report['screens'] == [{'width': 1800, 'height': 1000, 'DPR': 1.}]
            self.run_flows()
            self.report['result'] = 'PASS'
        except Exception:
            self.report['error'] = traceback.format_exc()
        finally:
            self.tool('mouseup', 1)
            self.tool('keyup', 'Shift_L')
            self.tool('keyup', 'Control_L')
            self.save_image('final-inspector-phase')
            self.report['check_count'] = len(self.report['checks'])
            self.report['image_count'] = len(self.report['images'])
            (self.output / 'result.json').write_text(json.dumps(self.report, indent=2) + '\n')
            print('SIMWORLD_INSPECTOR_PHASE_RESULT=' + json.dumps(self.report), flush=True)
            self.app.shutdown()
            self.app.qt.exit(0 if self.report['result'] == 'PASS' else 1)


def main():
    check_display()
    os.environ['QT_QPA_PLATFORM'] = 'xcb'
    from PySide6.QtCore import QTimer
    probe = InspectorPhaseProbe(sys.argv[1])
    QTimer.singleShot(300, probe.exercise)
    return probe.app.qt.exec()


if __name__ == '__main__':
    raise SystemExit(main())
