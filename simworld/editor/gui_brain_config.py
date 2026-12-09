"""Detached typed policy configuration and a clearly marked JSON fallback."""
from copy import deepcopy
import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QWidget,
                              QLabel, QComboBox, QCheckBox, QLineEdit, QPlainTextEdit, QPushButton)

from ..brains import BRAINS
from ..registry import COMPONENTS
from .commands import SetFields
from .desktop_model import parse_value, value_text
from .errors import ValidationError
from .fields import widget_kind
from .policy_schemas import policy_schema, validate_policy_params
from .selection_tools import _equal
from .gui_help import set_help
from .help_content import parameter_help


class BrainConfigDialog(QDialog):
    def __init__(self, desktop, entity, parent=None):
        super().__init__(parent or desktop.main)
        self.desktop, self.entity = desktop, entity
        self.world, self.epoch = desktop.session.world, desktop.controller.epoch
        self.instance = self.world.get(entity, 'Brain')
        self.cls = COMPONENTS.get('Brain').cls
        self.initial_kind, self.initial_params = self.instance.kind, deepcopy(self.instance.params)
        self.controls, self.schema = {}, None
        self._building = False
        self.setWindowTitle(f'Configure Brain — entity {entity}')
        self.resize(730, 620)
        layout = QVBoxLayout(self)
        self.kind = QComboBox()
        self.kind.setObjectName('brain_policy_kind')
        self.kind.setAccessibleName('Brain policy kind')
        self.kind.addItems(sorted(BRAINS.names()))
        if self.initial_kind not in BRAINS:
            self.kind.addItem(self.initial_kind)
        self.kind.setCurrentText(self.initial_kind)
        layout.addWidget(self.kind)
        self.explanation = QLabel()
        self.explanation.setWordWrap(True)
        self.explanation.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.explanation)
        self.advanced_toggle = QCheckBox('Advanced JSON parameters')
        layout.addWidget(self.advanced_toggle)
        self.automatic_step = QCheckBox('Automatic step: speed × dt (None; zero means no movement)')
        self.automatic_step.toggled.connect(self.update_step)
        layout.addWidget(self.automatic_step)
        self.typed_panel = QWidget()
        self.form = QFormLayout(self.typed_panel)
        layout.addWidget(self.typed_panel)
        self.advanced = QPlainTextEdit()
        self.advanced.setObjectName('brain_advanced_params')
        self.advanced.setAccessibleName('Advanced Brain parameters JSON')
        layout.addWidget(self.advanced, 1)
        self.rule_conditions_button = QPushButton('Edit rule conditions…')
        self.rule_conditions_button.clicked.connect(self.edit_conditions)
        layout.addWidget(self.rule_conditions_button)
        self.rule_actions_button = QPushButton('Edit rule actions and examples…')
        self.rule_actions_button.setObjectName('brain_rule_actions')
        self.rule_actions_button.clicked.connect(self.edit_actions)
        layout.addWidget(self.rule_actions_button)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.error.setStyleSheet('color: #b42a24')
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        self.cancel_button, self.apply_button = QPushButton('Cancel'), QPushButton('Apply Brain configuration')
        self.cancel_button.clicked.connect(self.reject)
        self.apply_button.clicked.connect(self.apply_changes)
        self.apply_button.setEnabled(desktop.session.mode == 'edit')
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.apply_button)
        layout.addLayout(buttons)
        self.kind.currentTextChanged.connect(self.select_policy)
        self.advanced_toggle.toggled.connect(self.change_mode)
        self.select_policy()

    def select_policy(self, *args):
        self._building = True
        kind = self.kind.currentText()
        self.policy_class = BRAINS.get(kind) if kind in BRAINS else None
        self.schema = policy_schema(kind, self.world)
        params = deepcopy(self.initial_params) if kind == self.initial_kind else {}
        if kind == 'rule' and kind != self.initial_kind:
            params['rules'] = []
        while self.form.count():
            item = self.form.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.controls = {}
        self.fill_controls(params)
        try:
            text = json.dumps(params, indent=2, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError):
            text = repr(params)
        self.advanced.setPlainText(text)
        reason = ''
        if kind == self.initial_kind:
            try:
                validate_policy_params(self.world, kind, params)
            except Exception as error:
                reason = f'Current parameters need correction: {error}'
        advanced = self.schema is None or bool(reason)
        self.advanced_toggle.setChecked(advanced)
        self.advanced_toggle.setEnabled(self.schema is not None)
        self.explanation.setText((self.schema.doc + '\nTyped parameters use editor validation; enabled world modules run behavior.'
                                  if self.schema is not None else
                                  'Advanced fallback: this registered custom policy has no typed parameter schema. '
                                  'Only finite JSON data is checked; its constructor and behavior are not executed here.')
                                 + ('\n' + reason if reason else ''))
        self.error.clear()
        self._building = False
        self.show_mode()

    def fill_controls(self, params):
        if self.schema is None:
            return
        for parameter in self.schema.params:
            name = parameter.info.name
            value = params.get(name, deepcopy(parameter.default))
            if name in self.controls:
                control = self.controls[name]
            else:
                if parameter.choices_source:
                    control = QComboBox()
                    control.addItem('(choose a value)', None)
                    for choice in parameter.choices:
                        control.addItem(str(choice), choice)
                elif parameter.info.type == 'bool':
                    control = QCheckBox()
                else:
                    control = QLineEdit()
                control.setObjectName('brain_param_' + name)
                self.controls[name] = control
                self.form.addRow(name + (' *' if parameter.required else ''), control)
            syntax = parameter_help('brain', self.kind.currentText(), parameter.info,
                                    'choice' if isinstance(control, QComboBox) else self.parameter_kind(name, parameter),
                                    parameter.choices, checkbox=isinstance(control, QCheckBox), required=parameter.required)
            if parameter.required:
                syntax += '\nRequired parameter: choose or enter a value before Apply.'
            if parameter.nullable:
                syntax += '\nThis parameter also permits null; use its Automatic option where provided.'
            set_help(control, syntax + '\nThis edits a detached Brain draft. Apply Brain configuration commits it; browsing does not run a policy.')
            if isinstance(control, QComboBox):
                index = control.findData(value)
                if index < 0 and value is not None:
                    control.addItem(str(value) + ' (unavailable)', value)
                    index = control.count() - 1
                control.setCurrentIndex(max(0, index))
            elif isinstance(control, QCheckBox):
                control.setChecked(value is True)
            else:
                kind = self.parameter_kind(name, parameter)
                text = '' if value is None and parameter.required else value_text(kind, value)
                control.setText(text)
        self.automatic_step.setChecked(self.kind.currentText() == 'random_walk' and params.get('step') is None)
        self.update_step()

    def parameter_kind(self, name, parameter):
        return 'json' if self.kind.currentText() == 'rule' else widget_kind(parameter.info)

    def update_step(self, *args):
        if 'step' in self.controls:
            self.controls['step'].setEnabled(not self.automatic_step.isChecked())

    def typed_params(self):
        result = {}
        for parameter in self.schema.params:
            name, control = parameter.info.name, self.controls[parameter.info.name]
            if name == 'step' and self.kind.currentText() == 'random_walk' and self.automatic_step.isChecked():
                result[name] = None
            elif isinstance(control, QComboBox):
                result[name] = control.currentData()
            elif isinstance(control, QCheckBox):
                result[name] = control.isChecked()
            else:
                result[name] = parse_value(self.parameter_kind(name, parameter), control.text())
        return result

    def change_mode(self, advanced):
        if self._building:
            return
        try:
            if advanced:
                params = self.typed_params()
                self.advanced.setPlainText(json.dumps(params, indent=2, ensure_ascii=False, allow_nan=False))
            else:
                params = parse_value('json', self.advanced.toPlainText())
                if not isinstance(params, dict):
                    raise ValidationError('Parameters must be a JSON object.')
                allowed = {parameter.info.name for parameter in self.schema.params}
                if params.keys() - allowed:
                    raise ValidationError('Unknown parameters cannot be represented in the typed form. Correct them in Advanced JSON.')
                for parameter in self.schema.params:
                    if parameter.info.type == 'bool' and parameter.info.name in params and type(params[parameter.info.name]) is not bool:
                        raise ValidationError('Correct invalid boolean values in Advanced JSON first.')
                self.fill_controls(params)
        except Exception as error:
            self.error.setText(str(error))
            self.advanced_toggle.blockSignals(True)
            self.advanced_toggle.setChecked(not advanced)
            self.advanced_toggle.blockSignals(False)
        else:
            self.error.clear()
        self.show_mode()

    def show_mode(self):
        advanced = self.advanced_toggle.isChecked()
        self.typed_panel.setVisible(not advanced)
        self.advanced.setVisible(advanced)
        self.automatic_step.setVisible(not advanced and self.kind.currentText() == 'random_walk')
        self.rule_conditions_button.setVisible(self.kind.currentText() == 'rule')
        self.rule_conditions_button.setEnabled(self.schema is not None and self.kind.currentText() == 'rule')
        self.rule_actions_button.setVisible(self.kind.currentText() == 'rule')
        self.rule_actions_button.setEnabled(self.schema is not None and self.kind.currentText() == 'rule')

    def edit_actions(self):
        if self.kind.currentText() != 'rule' or self.schema is None:
            return
        from .gui_rule_actions import RuleActionsDialog
        try:
            params = self.current_params()
            with self.desktop.modal_operation():
                self.actions_dialog = RuleActionsDialog(self.desktop, params, self)
                accepted = self.actions_dialog.exec() == QDialog.DialogCode.Accepted
            if accepted:
                params = self.actions_dialog.result_params
                self.fill_controls(params)
                self.advanced.setPlainText(json.dumps(params, indent=2, ensure_ascii=False, allow_nan=False))
                self.error.clear()
        except Exception as error:
            self.error.setText(str(error))

    def edit_conditions(self):
        if self.kind.currentText() != 'rule' or self.schema is None:
            return
        from .gui_rule_conditions import RuleConditionsDialog
        try:
            params = self.current_params()
            with self.desktop.modal_operation():
                self.conditions_dialog = RuleConditionsDialog(self.desktop, params, self)
                accepted = self.conditions_dialog.exec() == QDialog.DialogCode.Accepted
            if accepted:
                params = self.conditions_dialog.result_params
                self.fill_controls(params)
                self.advanced.setPlainText(json.dumps(params, indent=2, ensure_ascii=False, allow_nan=False))
                self.error.clear()
        except Exception as error:
            self.error.setText(str(error))

    def current_params(self):
        return parse_value('json', self.advanced.toPlainText()) if self.advanced_toggle.isChecked() else self.typed_params()

    def apply_changes(self):
        def apply():
            session, kind = self.desktop.session, self.kind.currentText()
            if (session.mode != 'edit' or session.world is not self.world or self.desktop.controller.epoch != self.epoch
                    or not self.world.is_alive(self.entity) or self.world.get(self.entity, 'Brain') is not self.instance
                    or COMPONENTS.get('Brain').cls is not self.cls
                    or (BRAINS.get(kind) if kind in BRAINS else None) is not self.policy_class
                    or not _equal((self.instance.kind, self.instance.params), (self.initial_kind, self.initial_params))):
                raise ValidationError('Brain target/configuration changed. Cancel and reopen this form.')
            prefix = f'entity.{self.entity}.Brain.'
            if any(key.startswith(prefix) and row.pending for key, row in self.desktop.drafts.items()):
                raise ValidationError('Apply or discard the existing Brain field draft before configuring it.')
            params = validate_policy_params(self.world, kind, self.current_params())
            if kind == self.initial_kind:
                try:
                    previous = validate_policy_params(self.world, kind, self.initial_params)
                except ValidationError:
                    previous = None
                if previous is not None and _equal(params, previous):
                    params = deepcopy(self.initial_params)
            session.execute(SetFields(self.entity, 'Brain', {'kind': kind, 'params': params}))
        self.desktop.call(apply)
        if self.desktop.last_error:
            self.error.setText(self.desktop.last_error)
        else:
            self.accept()
