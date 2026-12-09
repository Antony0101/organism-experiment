"""Detached rule requests and examples; scene changes wait for Brain Apply."""
from copy import deepcopy
import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QWidget,
                              QLabel, QListWidget, QComboBox, QCheckBox, QLineEdit,
                              QPushButton, QPlainTextEdit, QScrollArea)

from ..brains import BRAINS
from .desktop_model import parse_value, value_text
from .errors import ValidationError
from .fields import widget_kind, field_choices
from .policy_schemas import policy_schema
from .rule_actions import (action_choices, action_fields, validate_rule_spec, rule_actions,
                           replace_rule_actions, rule_presets, append_preset)
from .rule_conditions import rule_data
from .selection_tools import _equal
from .gui_help import set_help
from .help_content import parameter_help


class RuleActionsDialog(QDialog):
    def __init__(self, desktop, params, parent=None):
        super().__init__(parent or desktop.main)
        self.desktop, self.world = desktop, desktop.session.world
        self.draft_params, self.result_params = deepcopy(params), None
        self.current_index, self.current_action = -1, -1
        self._loading, self._fatal, self._rule_unsupported, self._unsupported = False, False, False, False
        self._specs, self.controls, self.null_controls, self.reference_buttons = [], {}, {}, {}
        self.setWindowTitle('Rule actions and examples — detached configuration draft')
        self.resize(850, 790)
        layout = QVBoxLayout(self)
        note = QLabel('Rules run in order; the first matching rule supplies its ordered actions. '
                      'Examples append rules after existing rules. An earlier Always rule can hide later rules. '
                      'Use this draft, then Apply in the Brain form to change the scene.')
        note.setWordWrap(True)
        layout.addWidget(note)
        self.rules = QListWidget()
        self.rules.setObjectName('rule_action_rules')
        self.rules.setMaximumHeight(100)
        layout.addWidget(self.rules)
        self.button_row(layout, (
            ('Add rule', 'add_rule_button', self.add_rule),
            ('Remove rule', 'remove_rule_button', self.remove_rule),
            ('Rule up', 'rule_up_button', lambda: self.move_rule(-1)),
            ('Rule down', 'rule_down_button', lambda: self.move_rule(1))))
        presets = QHBoxLayout()
        self.preset = QComboBox()
        self.preset.setObjectName('rule_action_preset')
        self.preset.addItems(rule_presets(self.world))
        self.append_preset_button = QPushButton('Append example')
        self.append_preset_button.clicked.connect(self.append_example)
        presets.addWidget(self.preset, 1)
        presets.addWidget(self.append_preset_button)
        layout.addLayout(presets)
        self.actions = QListWidget()
        self.actions.setObjectName('rule_action_requests')
        self.actions.setMaximumHeight(95)
        layout.addWidget(self.actions)
        self.button_row(layout, (
            ('Add action', 'add_action_button', self.add_action),
            ('Remove action', 'remove_action_button', self.remove_action),
            ('Action up', 'action_up_button', lambda: self.move_action(-1)),
            ('Action down', 'action_down_button', lambda: self.move_action(1))))
        choices = QHBoxLayout()
        self.spec_type, self.spec_kind = QComboBox(), QComboBox()
        self.spec_type.setObjectName('rule_request_type')
        self.spec_kind.setObjectName('rule_request_kind')
        self.spec_type.addItems(['Action', 'Delegate policy'])
        choices.addWidget(self.spec_type)
        choices.addWidget(self.spec_kind, 1)
        layout.addLayout(choices)
        self.typed_panel = QWidget()
        self.form = QFormLayout(self.typed_panel)
        self.typed_scroll = QScrollArea()
        self.typed_scroll.setWidgetResizable(True)
        self.typed_scroll.setWidget(self.typed_panel)
        self.typed_scroll.setMinimumHeight(85)
        self.typed_scroll.setMaximumHeight(215)
        layout.addWidget(self.typed_scroll, 1)
        self.summary = QLabel()
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        layout.addWidget(QLabel('Advanced view of selected rule (read-only; unsupported requests are retained)'))
        self.advanced = QPlainTextEdit()
        self.advanced.setObjectName('rule_action_advanced')
        self.advanced.setReadOnly(True)
        self.advanced.setMaximumHeight(125)
        layout.addWidget(self.advanced, 1)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.error.setStyleSheet('color: #b42a24')
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        self.cancel_button, self.apply_button = QPushButton('Cancel'), QPushButton('Use actions in Brain draft')
        self.cancel_button.clicked.connect(self.reject)
        self.apply_button.clicked.connect(self.apply_actions)
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.apply_button)
        layout.addLayout(buttons)
        self.rules.currentRowChanged.connect(self.select_rule)
        self.actions.currentRowChanged.connect(self.select_action)
        self.spec_type.currentTextChanged.connect(self.change_type)
        self.spec_kind.currentTextChanged.connect(self.change_kind)
        try:
            rule_data(self.draft_params)
            self.refresh_rules(0)
        except Exception as error:
            self._fatal = True
            self.error.setText(str(error))
            self.set_advanced(params)
        self.update_buttons()

    def button_row(self, layout, definitions):
        row = QHBoxLayout()
        for label, attribute, callback in definitions:
            button = QPushButton(label)
            button.clicked.connect(callback)
            setattr(self, attribute, button)
            row.addWidget(button)
        layout.addLayout(row)

    def rule_list(self):
        target = self.draft_params['rules']
        return target.setdefault('rules', []) if isinstance(target, dict) else target

    def set_advanced(self, value):
        try:
            text = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError):
            text = repr(value)
        self.advanced.setPlainText(text)

    def refresh_rules(self, index):
        self.current_index, self.current_action = -1, -1
        self.rules.blockSignals(True)
        self.rules.clear()
        for number, rule in enumerate(self.rule_list()):
            self.rules.addItem(f'Rule {number + 1} — {rule.get("when") or "Always"}')
        self.rules.setCurrentRow(index if self.rules.count() else -1)
        self.rules.blockSignals(False)
        self.select_rule(self.rules.currentRow())

    def save_action(self):
        if self.current_action < 0 or self._unsupported:
            return
        # Untouched requests retain their exact raw data, including stale
        # references and omitted defaults. Changed/new specs still pass the
        # shared validator before they enter the parent draft.
        if _equal(self.control_snapshot(), self._control_baseline):
            return
        key = 'action' if self.spec_type.currentIndex() == 0 else 'brain'
        spec = {key: self.spec_kind.currentText()}
        for info in self._fields:
            name, control = info.name, self.controls[info.name]
            if name in self.null_controls and self.null_controls[name].isChecked():
                spec[name] = None
            elif isinstance(control, QComboBox):
                spec[name] = control.currentData()
            elif isinstance(control, QCheckBox):
                spec[name] = control.isChecked()
            else:
                spec[name] = parse_value(widget_kind(info), control.text())
        validated = validate_rule_spec(self.world, spec)
        original = self._specs[self.current_action]
        try:
            unchanged = _equal(validated, validate_rule_spec(self.world, original))
        except ValidationError:
            unchanged = False
        if not unchanged:
            self._specs[self.current_action] = validated
        self._control_baseline = self.control_snapshot()

    def control_snapshot(self):
        values = []
        for info in self._fields:
            control = self.controls[info.name]
            value = (deepcopy(control.currentData()) if isinstance(control, QComboBox) else
                     control.isChecked() if isinstance(control, QCheckBox) else control.text())
            automatic = self.null_controls.get(info.name)
            values.append((info.name, value, automatic.isChecked() if automatic is not None else None))
        return self.spec_type.currentIndex(), self.spec_kind.currentText(), tuple(values)

    def save_current(self):
        if self.current_index < 0 or self._rule_unsupported:
            return
        self.save_action()
        self.draft_params = replace_rule_actions(self.world, self.draft_params, self.current_index, self._specs)

    def select_rule(self, index):
        try:
            self.save_current()
        except Exception as error:
            self.error.setText(str(error))
            self.rules.blockSignals(True)
            self.rules.setCurrentRow(self.current_index)
            self.rules.blockSignals(False)
            return
        self.current_index, self.current_action = index, -1
        self._rule_unsupported = False
        self.error.clear()
        if index < 0:
            self._specs = []
            self.set_advanced(self.draft_params)
        else:
            self.set_advanced(self.rule_list()[index])
            try:
                self._specs = list(rule_actions(self.draft_params, index))
            except Exception as error:
                self._rule_unsupported, self._specs = True, []
                self.summary.setText('Advanced request: ' + str(error) + ' Original rule is retained.')
        self.refresh_actions(0)

    def refresh_actions(self, index):
        self.current_action = -1
        self.actions.blockSignals(True)
        self.actions.clear()
        for number, spec in enumerate(self._specs):
            key = 'action' if 'action' in spec else 'brain'
            self.actions.addItem(f'{number + 1}. {key}: {spec[key]}')
        self.actions.setCurrentRow(index if self.actions.count() else -1)
        self.actions.blockSignals(False)
        self.select_action(self.actions.currentRow())

    def select_action(self, index):
        try:
            self.save_action()
        except Exception as error:
            self.error.setText(str(error))
            self.actions.blockSignals(True)
            self.actions.setCurrentRow(self.current_action)
            self.actions.blockSignals(False)
            return
        self.current_action, self._unsupported = index, False
        self.error.clear()
        self.clear_form()
        if index < 0:
            if not self._rule_unsupported:
                self.summary.setText('No actions: matching this rule does nothing.' if self.current_index >= 0
                                     else 'Add a rule or append an example to begin.')
            self.update_buttons()
            return
        spec = self._specs[index]
        self._loading = True
        try:
            key = 'action' if 'action' in spec else 'brain'
            if key == 'action':
                name = self.world.actions.find(spec[key]).name
                fields = action_fields(self.world, name)
                nullable = set()
            else:
                name = spec[key]
                schema = policy_schema(name, self.world)
                if name == 'rule' or schema is None:
                    raise ValidationError('This delegate has no supported typed form.')
                fields = tuple(parameter.info for parameter in schema.params)
                nullable = {parameter.info.name for parameter in schema.params if parameter.nullable}
            if spec.keys() - {key, *(info.name for info in fields)}:
                raise ValidationError('Unknown parameters require Advanced JSON.')
            if any(info.type == 'bool' and info.name in spec and type(spec[info.name]) is not bool for info in fields):
                raise ValidationError('Invalid boolean parameters require Advanced JSON.')
            self.spec_type.setCurrentIndex(0 if key == 'action' else 1)
            self.fill_kinds()
            self.spec_kind.setCurrentText(name)
            self._fields = fields
            for info in fields:
                parameter = next((p for p in schema.params if p.info.name == info.name), None) if key == 'brain' else None
                choices = parameter.choices if parameter is not None and parameter.choices_source else field_choices(info)
                value = spec.get(info.name, deepcopy(info.default))
                if choices or (parameter is not None and parameter.choices_source) or widget_kind(info) == 'choice':
                    control = QComboBox()
                    control.addItem('(choose a value)', None)
                    for choice in choices:
                        control.addItem(str(choice), choice)
                    selected = control.findData(value)
                    if selected < 0 and value is not None:
                        control.addItem(str(value) + ' (unavailable)', value)
                        selected = control.count() - 1
                    control.setCurrentIndex(max(0, selected))
                elif info.type == 'bool':
                    control = QCheckBox()
                    control.setChecked(value is True)
                else:
                    control = QLineEdit('' if value is None else value_text(widget_kind(info), value))
                control.setObjectName('rule_action_param_' + info.name)
                required = parameter.required if parameter is not None else info.meta.get('required', False)
                syntax = parameter_help(key, name, info,
                                        'choice' if isinstance(control, QComboBox) else widget_kind(info), choices,
                                        checkbox=isinstance(control, QCheckBox), required=required)
                if required:
                    syntax += '\nRequired parameter: choose or enter a value.'
                set_help(control, syntax + '\nThis changes the selected request in the detached rule draft. Use actions in Brain draft, then Apply Brain configuration to commit it.')
                self.controls[info.name] = control
                row = QWidget()
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(0, 0, 0, 0)
                row_layout.addWidget(control, 1)
                if info.name in nullable:
                    automatic = QCheckBox('Automatic (None)')
                    set_help(automatic, 'Use this policy parameter’s automatic behavior (null) instead of the numeric value. Uncheck to enter an explicit value. This changes the detached rule draft only.')
                    automatic.setChecked(value is None)
                    automatic.toggled.connect(lambda checked, field=control: field.setEnabled(not checked))
                    control.setEnabled(value is not None)
                    self.null_controls[info.name] = automatic
                    row_layout.addWidget(automatic)
                if widget_kind(info) == 'entity':
                    choose = QPushButton('Choose…')
                    set_help(choose, 'Choose a live entity ID for this action parameter. This updates the detached request; it does not execute the action.')
                    choose.clicked.connect(lambda checked=False, name=info.name: self.choose_reference(name))
                    self.reference_buttons[info.name] = choose
                    row_layout.addWidget(choose)
                self.form.addRow(info.name + (' *' if required else ''), row)
            self.summary.setText('Edit this request; requests run in the listed order. Conditions and rule metadata are retained.')
            self._control_baseline = self.control_snapshot()
        except Exception as error:
            self._unsupported = True
            self.summary.setText('Advanced request (read-only): ' + str(error) + ' Original data is retained.')
        finally:
            self._loading = False
        self.update_buttons()

    def clear_form(self):
        while self.form.count():
            item = self.form.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.controls, self.null_controls, self.reference_buttons, self._fields = {}, {}, {}, ()
        self._control_baseline = None

    def fill_kinds(self):
        self.spec_kind.clear()
        if self.spec_type.currentIndex() == 0:
            self.spec_kind.addItems(action_choices(self.world))
        else:
            self.spec_kind.addItems(sorted(name for name in BRAINS.names()
                                           if name != 'rule' and policy_schema(name, self.world) is not None))

    def change_type(self, *args):
        if self._loading or self.current_action < 0 or self._unsupported:
            return
        self._loading = True
        self.fill_kinds()
        self._loading = False
        self.change_kind()

    def change_kind(self, *args):
        if self._loading or self.current_action < 0 or self._unsupported:
            return
        key = 'action' if self.spec_type.currentIndex() == 0 else 'brain'
        self._specs[self.current_action] = {key: self.spec_kind.currentText()}
        index, self.current_action = self.current_action, -1
        self.select_action(index)
        self.actions.item(index).setText(f'{index + 1}. {key}: {self.spec_kind.currentText()}')

    def choose_reference(self, name):
        from .gui_entity_reference import EntityReferenceDialog
        try:
            current = parse_value('entity', self.controls[name].text())
        except ValidationError:
            current = 0
        with self.desktop.modal_operation():
            self.reference_dialog = EntityReferenceDialog(self.desktop, current, parent=self)
            accepted = self.reference_dialog.exec() == QDialog.DialogCode.Accepted
        if accepted:
            self.controls[name].setText(str(self.reference_dialog.selected_id))

    def update_buttons(self):
        rule = self.current_index >= 0 and not self._fatal
        action = rule and self.current_action >= 0 and not self._rule_unsupported
        for button in (self.add_rule_button, self.append_preset_button, self.preset, self.apply_button):
            button.setEnabled(not self._fatal)
        for button in (self.remove_rule_button, self.rule_up_button, self.rule_down_button):
            button.setEnabled(rule)
        self.add_action_button.setEnabled(rule and not self._rule_unsupported and bool(action_choices(self.world)))
        for button in (self.remove_action_button, self.action_up_button, self.action_down_button):
            button.setEnabled(action)
        for control in (self.spec_type, self.spec_kind, self.typed_panel):
            control.setEnabled(action and not self._unsupported)

    def perform(self, operation):
        try:
            operation()
        except Exception as error:
            self.error.setText(str(error))

    def add_rule(self):
        def add():
            self.save_current()
            self.rule_list().append({'do': []})
            self.refresh_rules(len(self.rule_list()) - 1)
        self.perform(add)

    def remove_rule(self):
        if self.current_index < 0:
            return
        index = self.current_index
        self.rule_list().pop(index)
        self.refresh_rules(min(index, len(self.rule_list()) - 1))

    def move_rule(self, delta):
        def move():
            index, target = self.current_index, self.current_index + delta
            if index < 0 or not 0 <= target < len(self.rule_list()):
                return
            self.save_current()
            rules = self.rule_list()
            rules[index], rules[target] = rules[target], rules[index]
            self.refresh_rules(target)
        self.perform(move)

    def append_example(self):
        def append():
            self.save_current()
            index = len(self.rule_list())
            self.draft_params = append_preset(self.world, self.draft_params, self.preset.currentText())
            self.refresh_rules(index)
        self.perform(append)

    def add_action(self):
        def add():
            if self.current_index < 0 or self._rule_unsupported:
                return
            self.save_action()
            self._specs.append({'action': action_choices(self.world)[0]})
            self.refresh_actions(len(self._specs) - 1)
        self.perform(add)

    def remove_action(self):
        if self.current_action < 0:
            return
        index = self.current_action
        self._specs.pop(index)
        self.refresh_actions(min(index, len(self._specs) - 1))

    def move_action(self, delta):
        def move():
            index, target = self.current_action, self.current_action + delta
            if index < 0 or not 0 <= target < len(self._specs):
                return
            self.save_action()
            self._specs[index], self._specs[target] = self._specs[target], self._specs[index]
            self.refresh_actions(target)
        self.perform(move)

    def apply_actions(self):
        def apply():
            if self._fatal:
                return
            self.save_current()
            self.result_params = deepcopy(self.draft_params)
            self.accept()
        self.perform(apply)
