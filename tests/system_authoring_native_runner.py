"""EV2-087 real-X11 system authoring; setup/external edits are labeled explicitly.

All claimed editor actions enter through xdotool. Qt supplies observations,
geometry, screenshots, timer orchestration and waits, never injected input.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop_native_runner import check_display
from inspector_phase_native_runner import InspectorPhaseProbe


FIXTURE_SOURCE = '''from simworld import component, system
@component
class NativeSystemData:
    value: int = 7
@system(name='native_fixture_probe', stage='update', order=90)
def native_fixture_probe(world):
    world.resources.setdefault('fixture_trace', []).append(world.tick)
'''


def source(amount=3, every=1, *, fail_step=False, fail_setup=False):
    body = ('    raise RuntimeError("native step refused")\n' if fail_step else
            f"    world.resources.setdefault('custom_trace', []).append([world.tick, {amount}])\n")
    text = ("from simworld import system\n"
            f"@system(name='native_custom', stage='update', order=50, every={every})\n"
            "def native_custom(world):\n" + body)
    if fail_setup:
        text += '\ndef setup(world):\n    raise RuntimeError("native activation refused")\n'
    return text


class SystemAuthoringProbe(InspectorPhaseProbe):
    """Reuse physical-input helpers without running the earlier inspector flows."""

    def __init__(self, output):
        import numpy as np
        import PySide6
        from PySide6.QtCore import QSettings
        from simworld import Appearance, Position, World
        from simworld.editor import EditorSession
        from simworld.editor.gui_qt import DesktopApp
        from simworld.editor.project import ProjectManager
        from simworld.registry import COMPONENTS

        self.output = Path(output).resolve()
        self.output.mkdir(parents=True, exist_ok=True)
        project = ProjectManager.create(Path(tempfile.mkdtemp(prefix='fixture-project-', dir=self.output)))
        self.fixture_path = project.new_plugin_file('native_fixture', FIXTURE_SOURCE)
        world = World(16, 12, seed=8707, shuffle_actions=False)
        world.define_terrain('land', 0, color=(55, 95, 65))
        world.fill_terrain('land')
        world.define_layer('sentinel', dtype='uint64', default=0)
        world.layers['sentinel'].data[:] = np.arange(16 * 12, dtype=np.uint64).reshape(12, 16) + np.uint64(2**63 + 87)
        project.load_plugins(world)
        cls = COMPONENTS.get('NativeSystemData').cls
        first = world.spawn(Position(3.5, 4.5), Appearance((230, 160, 50), 2), cls(7), name='System observer')
        second = world.spawn(Position(8.5, 6.5), cls(11), name='Second observer')
        world.rng.random(7)
        self.session = EditorSession(world, project=project)
        self.session.select(first)
        self.scene_path = self.session.save_scene(project.scene_path('native-system-authoring'))
        self.ids = {'first': first, 'second': second}
        self.app = DesktopApp(self.session, settings=QSettings(str(self.output / 'settings.ini'), QSettings.Format.IniFormat))
        self.app.main.resize(1120, 850)
        self.app.main.show()
        self.entities = self.app.open_window('Entities')
        self.entities.resize(1120, 900)
        self.components = self.app.open_window('Components')
        self.systems = self.app.open_window('Systems')
        self.systems.resize(1680, 920)
        self.app.timer.start()
        self.report = {'result': 'FAIL', 'checks': {}, 'images': {}, 'Qt': PySide6.__version__,
                       'scope': 'EV2-087 system authoring acceptance for EV2-078–086; new groups only',
                       'input': 'xdotool native X11 pointer, keyboard and focus; QTest waits only',
                       'fixture_setup': 'Static project, native_fixture component/system, two entities, uint64 sentinel layer and seeded RNG; initial scene saved before claimed actions',
                       'external_source_changes': 'Explicit fixture writes only simulate an external editor or race; all claimed authored template/source/schedule changes use native input',
                       'physical_dual_monitor': 'NOT RUN', 'mixed_dpi': 'NOT RUN',
                       'Wayland_Windows_macOS': 'NOT RUN'}
        self.editor = None
        self.path = project.plugins_dir / 'native_custom.py'

    @property
    def world(self):
        return self.session.world

    def passed(self, name):
        self.report['checks'][name] = 'PASS'
        print('EV2_087_PASS=' + name, flush=True)

    def plain_text(self, widget, value):
        self.click(widget)
        assert widget.hasFocus(), ('Physical source focus failed', widget.objectName())
        self.tool('key', 'ctrl+a')
        self.tool('key', 'BackSpace')
        # xdotool type omits newline characters on this X11 keymap. Send real
        # Return keys between lines instead of changing Qt's document directly.
        for index, line in enumerate(value.split('\n')):
            if index:
                self.tool('key', 'Return')
            if line:
                self.tool('type', '--clearmodifiers', '--delay', 2, '--', line)
        self.settle()

    def write_source(self, text):
        self.plain_text(self.editor.editor, text)
        assert self.editor.editor.toPlainText() == text and self.editor.draft.text == text, (
            repr(self.editor.editor.toPlainText()), repr(self.editor.draft.text), repr(text))

    def saved(self):
        self.click(self.editor.save_button)
        assert not self.editor.draft.pending, self.editor.action_error.text()
        assert self.path.read_text() == self.editor.draft.text

    def external(self, text):
        # Labeled external-actor fixture: never a claimed editor authoring action.
        self.path.write_text(text, encoding='utf-8')

    def activate(self, choice='disk', *, trigger=None, during=None):
        from simworld.editor.gui_source_activation import SourceActivationDialog
        def handle(dialog):
            assert dialog.saved_text.isReadOnly() and dialog.pending_text.isReadOnly()
            assert dialog.plan.disk_digest == sha256(dialog.plan._source_bytes).hexdigest()
            if during is not None:
                during(dialog)
            self.click({'disk': dialog.reload_button, 'save': dialog.save_reload_button,
                        'cancel': dialog.cancel_button}[choice])
        self.modal_workflow(trigger or (lambda: self.click(self.editor.reload_button)), SourceActivationDialog, handle)

    def conflict(self, choice, *, during=None):
        from simworld.editor.gui_source_editor import SourceConflictDialog
        def handle(dialog):
            assert dialog.disk_text.isReadOnly()
            if during is not None:
                during(dialog)
            self.save_image('external-review-' + choice + '-' + str(len(self.report['images'])), dialog)
            self.click({'cancel': dialog.cancel_button, 'reload': dialog.reload_button,
                        'overwrite': dialog.overwrite_button}[choice])
        self.modal_workflow(lambda: self.click(self.editor.save_button), SourceConflictDialog, handle)

    def apply_schedule(self, field, text):
        row = self.systems.form.rows['system.native_custom.' + field]
        self.text(row.input, text)
        self.click(row.apply)
        return row

    def undo_redo_keep(self, before, after, history):
        self.viewport_focus()
        self.key('ctrl+z')
        assert self.data_state() == before and self.history_state() == history
        self.key('ctrl+shift+z')
        assert self.data_state() == after

    def action(self, query):
        from PySide6.QtCore import Qt
        from simworld.editor.gui_action_search import ActionSearchDialog
        self.viewport_focus()
        def choose(dialog):
            self.text(dialog.search, query)
            target = next((dialog.results.topLevelItem(index) for index in range(dialog.results.topLevelItemCount())
                           if dialog.results.topLevelItem(index).data(0, Qt.ItemDataRole.UserRole) == 'save_all'), None)
            assert target is not None, (dialog.search.text(), query)
            self.choose_tree(dialog.results, target.text(0))
            self.click(dialog.run_button)
        self.modal_workflow(lambda: self.key('ctrl+shift+p'), ActionSearchDialog, choose)

    def open_scene_by_path(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication, QInputDialog
        from simworld.editor.gui_action_search import ActionSearchDialog
        errors, stage = [], [0]
        timer, watchdog = QTimer(), QTimer()
        timer.setSingleShot(True)
        watchdog.setSingleShot(True)
        def abort(error):
            errors.append(error)
            modal = QApplication.activeModalWidget()
            if modal is not None:
                modal.reject()
        def advance():
            modal = QApplication.activeModalWidget()
            try:
                if stage[0] == 0 and isinstance(modal, ActionSearchDialog):
                    from PySide6.QtCore import Qt
                    self.text(modal.search, 'Open scene by path')
                    target = next((modal.results.topLevelItem(index) for index in range(modal.results.topLevelItemCount())
                                   if modal.results.topLevelItem(index).data(0, Qt.ItemDataRole.UserRole) == 'open_path'), None)
                    assert target is not None, modal.search.text()
                    self.choose_tree(modal.results, target.text(0))
                    stage[0] = 1
                    self.click(modal.run_button)
                elif stage[0] == 1 and isinstance(modal, QInputDialog):
                    from PySide6.QtWidgets import QLineEdit
                    self.text(modal.findChild(QLineEdit), str(self.scene_path))
                    stage[0] = 2
                    self.key('Return')
            except Exception:
                abort(traceback.format_exc())
            if stage[0] != 2 and not errors:
                timer.start(80)
        timer.timeout.connect(advance)
        watchdog.timeout.connect(lambda: abort('Native scene path workflow timed out'))
        self.viewport_focus()
        timer.start(160)
        watchdog.start(45000)
        try:
            self.key('ctrl+shift+p')
            assert stage[0] == 2 and not errors, '\n'.join(errors)
            assert QApplication.activeModalWidget() is None
        finally:
            timer.stop()
            watchdog.stop()

    def run_template_source(self):
        from simworld.editor.gui_system_template import SystemTemplateDialog
        before = self.exact_state()
        def cancel(dialog):
            self.text(dialog.name_input, 'native_cancelled')
            assert dialog.source_preview.isReadOnly() and not dialog.plan.path.exists()
            self.save_image('template-before-cancel', dialog)
            self.click(dialog.cancel_button)
        self.modal_workflow(lambda: self.click(self.systems.create_system_button), SystemTemplateDialog, cancel)
        assert self.exact_state() == before and not self.path.with_name('native_cancelled.py').exists()
        def create(dialog):
            self.text(dialog.name_input, 'native_fixture')
            assert not dialog.create_button.isEnabled() and dialog.error_label.text()
            self.text(dialog.name_input, 'native_custom')
            assert dialog.plan.path == self.path and dialog.source_preview.toPlainText() == dialog.plan.source
            self.click(dialog.create_button)
        self.modal_workflow(lambda: self.click(self.systems.create_system_button), SystemTemplateDialog, create)
        self.editor = next(dialog for dialog in self.app.source_dialogs.values() if dialog.draft.plugin == 'plugin:native_custom')
        assert self.editor.isVisible() and not self.editor.editor.isReadOnly()
        assert self.exact_state() == before and 'native_custom' not in self.world._systems
        assert self.editor.draft.status(self.session).applied_digest is None
        self.passed('physical_template_cancel_name_conflict_create_file_only_no_registration')

        original = self.path.read_bytes()
        self.write_source('from simworld import system\ndef broken(:\n    pass\n')
        self.click(self.editor.check_button)
        assert 'SyntaxError' in self.editor.syntax_label.text() and str(self.path) in self.editor.syntax_label.text()
        self.click(self.editor.save_button)
        assert self.path.read_bytes() == original and self.editor.draft.pending
        assert self.exact_state() == before
        self.save_image('source-syntax-failure', self.editor)
        self.write_source(source(3))
        self.click(self.editor.check_button)
        assert 'not executed' in self.editor.syntax_label.text()
        self.saved()
        assert self.exact_state() == before and 'native_custom' not in self.world._systems
        assert self.editor.draft.status(self.session).applied_digest is None
        self.save_image('source-valid-saved-unapplied', self.editor)
        self.passed('physical_syntax_check_and_failed_valid_source_save_never_execute_or_dirty_scene')

        self.write_source(source(4))
        text, dialog = self.editor.draft.text, self.editor
        self.click(dialog.hide_button)
        self.combo(self.systems.plugins, self.systems.plugins.findText('plugin:native_custom'))
        self.click(self.systems.source_draft_button)
        assert self.editor is dialog and dialog.isVisible() and dialog.draft.text == text
        self.click(dialog.editor)
        self.key('ctrl+s')
        assert not dialog.draft.pending and self.path.read_text() == source(4)
        assert self.exact_state() == before and 'native_custom' not in self.world._systems
        self.passed('physical_created_buffer_hide_reopen_retention_and_local_ctrl_s_source_only')

    def run_external_conflicts(self):
        before = self.exact_state()
        self.write_source(source(5))
        self.external(source(8))
        pending = self.editor.draft.text
        self.conflict('cancel')
        assert self.editor.draft.pending and self.editor.draft.text == pending and self.path.read_text() == source(8)
        assert self.exact_state() == before
        self.conflict('reload')
        assert not self.editor.draft.pending and self.editor.draft.text == source(8)
        assert self.exact_state() == before
        self.passed('physical_external_change_cancel_and_use_reviewed_disk_no_execution')

        self.write_source(source(5))
        self.external(source(9))
        self.conflict('overwrite')
        assert self.path.read_text() == source(5) and not self.editor.draft.pending
        assert self.exact_state() == before
        self.write_source(source(6))
        self.external(source(10))
        self.conflict('overwrite', during=lambda dialog: self.external(source(11)))
        assert self.path.read_text() == source(11) and self.editor.draft.text == source(6) and self.editor.draft.pending
        assert self.editor.action_error.text() and self.exact_state() == before
        self.save_image('source-stale-external-review-rejected', self.editor)
        self.conflict('overwrite')
        assert self.path.read_text() == source(6) and not self.editor.draft.pending
        self.passed('physical_external_overwrite_and_stale_review_digest_rejection_preserve_text_file_world')

    def run_activation_and_schedule(self):
        before = self.exact_state()
        self.activate('cancel')
        assert 'native_custom' not in self.world._systems and self.exact_state() == before
        self.activate(during=lambda dialog: self.external(source(12)))
        assert 'native_custom' not in self.world._systems and self.exact_state() == before
        assert self.app.last_error and self.path.read_text() == source(12)
        self.save_image('activation-stale-reviewed-file-rejected', self.editor)
        self.activate()
        assert 'native_custom' in self.world._systems and not self.app.last_error
        status = self.editor.draft.status(self.session)
        assert status.applied_digest == sha256(self.path.read_bytes()).hexdigest() and not status.saved_differs_from_applied
        self.save_image('first-explicit-activation', self.editor)
        self.conflict('reload')  # Explicitly adopt the current saved text in this retained buffer.
        self.passed('physical_first_activation_cancel_stale_digest_guard_and_explicit_saved_code_load')

        self.choose_tree(self.systems.tree, 'native_custom', 1)
        before, history = self.data_state(), self.history_state()
        row = self.systems.form.rows['system.native_custom.stage']
        self.combo(row.stage_choices, row.stage_choices.findText('late'))
        assert row.pending and self.world._systems['native_custom'].stage == 'update'
        self.click(row.apply)
        after = self.data_state()
        assert self.world._systems['native_custom'].stage == 'late'
        self.undo_redo_keep(before, after, history)
        before, history = self.data_state(), self.history_state()
        row = self.apply_schedule('every', '0')
        assert row.pending and row.error.text() and self.data_state() == before and self.history_state() == history
        self.apply_schedule('every', '3')
        after = self.data_state()
        assert self.world._systems['native_custom'].every == 3
        self.undo_redo_keep(before, after, history)
        self.save_image('schedule-stage-frequency-and-eligibility', self.systems)
        self.passed('physical_stage_frequency_apply_validation_cross_window_exact_undo_redo')

    def run_observed_execution(self):
        self.choose_tree(self.systems.tree, 'native_custom', 1)
        panel = self.systems.observed_execution
        before, history = self.data_state(), self.history_state()
        self.click(panel.profile_checkbox)
        assert self.world.scheduler.profile and self.data_state() == before and self.history_state() == history
        self.toolbar('step')
        assert self.world.tick == 1 and self.world.resources['custom_trace'] == [[0, 12]]
        assert 'ran' in panel.status_label.text() and 'tick 0' in panel.status_label.text()
        self.toolbar('step')
        assert self.world.tick == 2 and self.world.resources['custom_trace'] == [[0, 12]]
        assert 'frequency skipped' in panel.status_label.text() and 'tick 1' in panel.status_label.text()
        self.toolbar('step')
        self.toolbar('step')
        assert self.world.tick == 4 and self.world.resources['custom_trace'] == [[0, 12], [3, 12]]
        assert 'ran' in panel.status_label.text() and 'tick 3' in panel.status_label.text()
        assert 'no sample' not in panel.timing_label.text() and 'Last observed duration' in panel.timing_label.text()
        assert not self.systems.form.rows['system.native_custom.every'].apply.isEnabled()
        self.save_image('actual-run-frequency-skip-profiler-paused', self.systems)
        last_pass, timings = self.world.scheduler.last_pass, dict(self.world.scheduler.timings)
        self.toolbar('stop')
        assert self.data_state() == before and self.history_state() == history and self.session.mode == 'edit'
        assert self.world.scheduler.last_pass is last_pass and self.world.scheduler.timings == timings
        assert 'retained' in panel.status_label.text() and 'tick 3' in panel.status_label.text()
        self.click(panel.reset_button)
        assert not self.world.scheduler.timings and self.world.scheduler.last_pass is last_pass
        self.click(panel.profile_checkbox)
        assert not self.world.scheduler.profile and self.data_state() == before and self.history_state() == history
        self.passed('physical_step_observes_actual_run_frequency_skip_profile_reset_and_exact_stop_retention')

        for field, reason in [('enabled', 'system disabled'), ('module', 'module disabled')]:
            before, history = self.data_state(), self.history_state()
            key = ('system.native_custom.enabled' if field == 'enabled' else 'module.plugin:native_custom.enabled')
            row = self.systems.form.rows[key]
            self.text(row.input, 'false')
            self.click(row.apply)
            self.toolbar('step')
            assert 'custom_trace' not in self.world.resources
            assert reason in panel.status_label.text()
            self.toolbar('stop')
            self.viewport_focus()
            self.key('ctrl+z')
            assert self.data_state() == before and self.history_state() == history
        self.passed('physical_system_and_module_disabled_actual_gates_restore_and_exact_undo')

    def run_failed_and_pending_activation(self):
        self.write_source(source(13, fail_setup=True))
        self.saved()
        before, fn = self.exact_state(), self.world._systems['native_custom'].fn
        applied = self.editor.draft.status(self.session).applied_digest
        self.activate()
        assert self.exact_state() == before and self.world._systems['native_custom'].fn is fn
        assert self.editor.draft.status(self.session).applied_digest == applied
        assert 'native activation refused' in self.app.last_error
        self.save_image('activation-runtime-failure-retained-live-code', self.editor)
        self.passed('physical_runtime_activation_failure_preserves_registrations_history_world_and_applied_hash')

        self.write_source(source(13, every=2))
        self.saved()
        before = self.exact_state()
        self.activate()
        assert self.exact_state() == before and self.world._systems['native_custom'].fn is fn
        assert self.world._systems['native_custom'].every == 3
        assert 'every' in self.app.last_error and self.editor.draft.status(self.session).applied_digest == applied
        self.save_image('activation-source-baseline-override-conflict', self.editor)
        self.passed('physical_incompatible_source_schedule_override_activation_rejects_without_partial_changes')

        self.write_source(source(15))
        payload = self.path.read_bytes()
        self.activate('cancel')
        assert self.editor.draft.pending and self.path.read_bytes() == payload
        self.activate('save')
        assert not self.editor.draft.pending and self.path.read_text() == source(15)
        assert self.editor.draft.status(self.session).applied_digest == sha256(self.path.read_bytes()).hexdigest()
        assert self.world._systems['native_custom'].every == 3 and self.world._systems['native_custom'].stage == 'late'
        self.write_source(source(16))
        text = self.editor.draft.text
        self.activate('disk')
        assert self.editor.draft.pending and self.editor.draft.text == text and self.path.read_text() == source(15)
        self.save_image('activation-reviewed-disk-retains-unsaved-buffer', self.editor)
        self.passed('physical_pending_save_and_reload_and_reload_saved_disk_keep_source_versions_distinct')

    def run_class_boundary(self):
        from simworld.registry import COMPONENTS
        custom_editor = self.editor
        self.select_entity(self.ids['first'])
        row = self.field_row('NativeSystemData', 'value')
        self.text(row.input, '9')
        self.choose_tree(self.systems.tree, 'native_fixture_probe', 1)
        system = self.systems.form.rows['system.native_fixture_probe.order']
        self.text(system.input, '-5')
        self.combo(self.systems.plugins, self.systems.plugins.findText('plugin:native_fixture'))
        self.click(self.systems.source_draft_button)
        self.editor = next(dialog for dialog in self.app.source_dialogs.values() if dialog.draft.plugin == 'plugin:native_fixture')
        self.plain_text(self.editor.editor, FIXTURE_SOURCE.replace('    value: int = 7', '    value: int = 7\n    extra: int = 2'))
        self.click(self.editor.save_button)
        assert not self.editor.draft.pending
        old_cls, store_order = COMPONENTS.get('NativeSystemData').cls, tuple(self.world._stores['NativeSystemData'])
        self.activate()
        assert COMPONENTS.get('NativeSystemData').cls is not old_cls
        assert tuple(self.world._stores['NativeSystemData']) == store_order
        assert [value.value for value in self.world._stores['NativeSystemData'].values()] == [7, 11]
        assert all(value.extra == 2 for value in self.world._stores['NativeSystemData'].values())
        assert not self.session.history.can_undo and 'cleared' in self.app.activation_message
        assert row.pending and row.stale and row.input.text() == '9'
        assert system.pending and system.stale and system.input.text() == '-5'
        before = self.data_state()
        self.click(self.app.main.conflict_button)
        self.save_image('reload-class-replacement-visible-conflicts', self.app._conflict_dialog)
        self.click(self.app._conflict_dialog.keep_button)
        assert row.pending and system.pending
        self.click(self.app.main.conflict_button)
        self.click(self.app._conflict_dialog.discard_button)
        assert not self.app.conflicting_drafts() and self.data_state() == before
        self.editor = custom_editor
        self.passed('physical_class_replacement_history_boundary_retains_visible_field_system_conflicts_keep_discard')

    def run_save_reopen(self):
        from simworld.editor import store_order
        before, history = self.data_state(), self.history_state()
        pending, payload = self.editor.draft.text, self.path.read_bytes()
        assert self.editor.draft.pending and payload.decode() == source(15)
        self.action('Save All review')
        assert not self.session.dirty and self.editor.draft.pending and self.editor.draft.text == pending
        assert self.path.read_bytes() == payload and self.data_state() == before and self.history_state() == history
        self.save_image('scene-save-all-leaves-python-buffer-unsaved', self.editor)
        old_world, old_document = self.world, self.session.document_id
        self.open_scene_by_path()
        assert not self.app.last_error, self.app.last_error
        assert self.world is not old_world and self.session.document_id != old_document
        assert self.data_state() == before, 'Reopen changed supported state, store order, sentinel bytes or RNG'
        assert self.world._systems['native_custom'].stage == 'late' and self.world._systems['native_custom'].every == 3
        assert self.editor.draft.pending and self.editor.draft.text == pending and self.editor.editor.isReadOnly()
        assert self.path.read_bytes() == payload
        assert self.world.modules['plugin:native_custom'].applied_source_digest == sha256(payload).hexdigest()
        assert not self.world.scheduler.profile and self.world.scheduler.last_pass is None
        self.choose_tree(self.systems.tree, 'native_custom', 1)
        self.toolbar('step')
        assert self.world.resources['custom_trace'] == [[0, 15]]
        self.toolbar('stop')
        assert self.data_state() == before and store_order(self.world) == before[3]
        self.save_image('reopened-authored-schedule-and-actual-execution', self.systems)
        self.passed('physical_scene_save_all_and_reopen_persist_schedule_execute_saved_code_keep_old_buffer_readonly')

    def run_flows(self):
        self.run_template_source()
        self.run_external_conflicts()
        self.run_activation_and_schedule()
        self.run_observed_execution()
        self.run_failed_and_pending_activation()
        self.run_class_boundary()
        self.run_save_reopen()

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
            self.save_image('final-system-authoring', self.systems)
            self.report['check_count'] = len(self.report['checks'])
            self.report['image_count'] = len(self.report['images'])
            self.report['final_source_sha256'] = sha256(self.path.read_bytes()).hexdigest() if self.path.exists() else None
            (self.output / 'result.json').write_text(json.dumps(self.report, indent=2) + '\n')
            print('SIMWORLD_SYSTEM_AUTHORING_RESULT=' + json.dumps(self.report), flush=True)
            self.app.shutdown()
            self.app.qt.exit(0 if self.report['result'] == 'PASS' else 1)


def main():
    check_display()
    os.environ['QT_QPA_PLATFORM'] = 'xcb'
    from PySide6.QtCore import QTimer
    probe = SystemAuthoringProbe(sys.argv[1])
    QTimer.singleShot(300, probe.exercise)
    return probe.app.qt.exec()


if __name__ == '__main__':
    raise SystemExit(main())
