"""Edit existing rule conditions while retaining actions and unsupported data."""
from copy import deepcopy
import json
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QListWidget,
                              QTableWidget, QComboBox, QPushButton, QPlainTextEdit)

from ..brains import DEFAULT_ALIASES
from ..registry import COMPONENTS
from .gui_help import set_help, set_table_help
from .help_content import RULE_OPERAND_HELP, RULE_OPERATOR_HELP
from .rule_conditions import (ConditionClause, condition_rows, validate_condition_rows,
                              condition_summary, rule_data, replace_rule_conditions)


class RuleConditionsDialog(QDialog):
    def __init__(self, desktop, params, parent=None):
        super().__init__(parent or desktop.main)
        self.desktop = desktop
        self.draft_params = deepcopy(params)
        self.result_params = None
        self.current_index = -1
        self._loading, self._unsupported, self._fatal = False, False, False
        self.setWindowTitle('Rule conditions — detached configuration draft')
        self.resize(870, 690)
        layout = QVBoxLayout(self)
        note = QLabel('Rules run in order; the first match supplies its existing actions. Conditions use AND in the '
                      'listed order. This window changes conditions only. Actions and aliases remain intact; '
                      'the Brain form requires a separate Apply to change the scene.')
        note.setWordWrap(True)
        layout.addWidget(note)
        self.rules = QListWidget()
        self.rules.setMaximumHeight(110)
        layout.addWidget(self.rules)
        self.conditions = QTableWidget(0, 3)
        self.conditions.setHorizontalHeaderLabels(['Left operand', 'Operator', 'Right operand'])
        set_table_help(self.conditions, (RULE_OPERAND_HELP, RULE_OPERATOR_HELP, RULE_OPERAND_HELP))
        self.conditions.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.conditions, 1)
        tools = QHBoxLayout()
        for label, attribute, callback in (
                ('Add condition', 'add_button', self.add_condition), ('Remove', 'remove_button', self.remove_condition),
                ('Move up', 'up_button', lambda: self.move_condition(-1)),
                ('Move down', 'down_button', lambda: self.move_condition(1))):
            button = QPushButton(label)
            button.clicked.connect(callback)
            setattr(self, attribute, button)
            tools.addWidget(button)
        layout.addLayout(tools)
        self.summary = QLabel()
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        layout.addWidget(QLabel('Advanced view of the selected rule (read-only; unsupported expressions are preserved)'))
        self.advanced = QPlainTextEdit()
        self.advanced.setReadOnly(True)
        layout.addWidget(self.advanced, 1)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.error.setStyleSheet('color: #b42a24')
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        self.cancel_button, self.apply_button = QPushButton('Cancel'), QPushButton('Use conditions in Brain draft')
        self.cancel_button.clicked.connect(self.reject)
        self.apply_button.clicked.connect(self.apply_conditions)
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.apply_button)
        layout.addLayout(buttons)
        try:
            rules, self.aliases = rule_data(self.draft_params)
            for index, rule in enumerate(rules):
                self.rules.addItem(f'Rule {index + 1} — existing actions retained')
        except Exception as error:
            self._fatal = True
            self.error.setText(str(error))
            self.set_advanced(params)
        self.rules.currentRowChanged.connect(self.select_rule)
        if self.rules.count():
            self.rules.setCurrentRow(0)
        else:
            self.summary.setText('No existing rules. Create rule/action data in Advanced JSON; action forms are a later step.')
            self.update_buttons()

    def set_advanced(self, value):
        try:
            text = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError):
            text = repr(value)
        self.advanced.setPlainText(text)

    def operand_choices(self):
        world = self.desktop.session.world
        choices = [*DEFAULT_ALIASES, *self.aliases, 'random', 'terrain', '0', '1', '20']
        choices += [f'{name}.{field.name}' for name, info in COMPONENTS.items() for field in info.fields
                    if field.serialize and re.fullmatch(r'[A-Za-z_]\w*\.[A-Za-z_]\w*', f'{name}.{field.name}')]
        choices += ['field:' + name for name in world.layers if name and not any(char.isspace() for char in name)]
        choices += [repr(name) for name in world.terrains.by_name]
        return tuple(dict.fromkeys(choices))

    def set_rows(self, rows):
        self._loading = True
        self.conditions.setRowCount(0)
        choices = self.operand_choices()
        for row, clause in enumerate(rows):
            self.conditions.insertRow(row)
            for column, value in ((0, clause.lhs), (2, clause.rhs)):
                control = QComboBox()
                control.setEditable(True)
                control.addItems(choices)
                text = str(value)
                control.setCurrentText(text)
                set_help(control, RULE_OPERAND_HELP)
                set_help(control.lineEdit(), RULE_OPERAND_HELP)
                control.original_operand = (text, deepcopy(value))
                control.currentTextChanged.connect(self.update_summary)
                self.conditions.setCellWidget(row, column, control)
            operator = QComboBox()
            operator.addItems(['<', '<=', '>', '>=', '==', '!='])
            operator.setCurrentText(clause.op)
            set_help(operator, RULE_OPERATOR_HELP)
            operator.currentTextChanged.connect(self.update_summary)
            self.conditions.setCellWidget(row, 1, operator)
        self._loading = False
        self.conditions.resizeColumnsToContents()

    def rows(self):
        result = []
        for row in range(self.conditions.rowCount()):
            operands = []
            for column in (0, 2):
                control = self.conditions.cellWidget(row, column)
                original_text, original_value = control.original_operand
                operands.append(deepcopy(original_value) if control.currentText() == original_text else control.currentText())
            result.append(ConditionClause(operands[0], self.conditions.cellWidget(row, 1).currentText(), operands[1]))
        return tuple(result)

    def save_current(self):
        if self.current_index < 0 or self._unsupported:
            return
        rows = self.rows()
        validate_condition_rows(rows, aliases=self.aliases, world=self.desktop.session.world)
        self.draft_params = replace_rule_conditions(self.draft_params, self.current_index, rows)

    def select_rule(self, index):
        try:
            self.save_current()
        except Exception as error:
            self.error.setText(str(error))
            self.rules.blockSignals(True)
            self.rules.setCurrentRow(self.current_index)
            self.rules.blockSignals(False)
            return
        self.current_index = index
        self.error.clear()
        rules, self.aliases = rule_data(self.draft_params)
        if not 0 <= index < len(rules):
            self.current_index = -1
            self._unsupported = False
            self.conditions.setRowCount(0)
            self.summary.setText('Select an existing rule to edit its conditions.')
            self.update_buttons()
            return
        rule = rules[index]
        self.set_advanced(rule)
        try:
            rows = condition_rows(rule.get('when'), aliases=self.aliases)
        except Exception as error:
            self._unsupported = True
            self.conditions.setRowCount(0)
            self.summary.setText('Advanced expression: ' + str(error) + ' Original rule data is preserved.')
        else:
            self._unsupported = False
            self.set_rows(rows)
            self.update_summary()
        self.update_buttons()

    def update_buttons(self):
        supported = self.current_index >= 0 and not self._unsupported and not self._fatal
        self.conditions.setEnabled(supported)
        for button in (self.add_button, self.remove_button, self.up_button, self.down_button):
            button.setEnabled(supported)
        self.apply_button.setEnabled(not self._fatal)

    def update_summary(self, *args):
        if self._loading or self._unsupported:
            return
        rows = self.rows()
        self.summary.setText(condition_summary(rows))
        try:
            validate_condition_rows(rows, aliases=self.aliases, world=self.desktop.session.world)
        except Exception as error:
            self.error.setText(str(error))
        else:
            self.error.clear()

    def add_condition(self):
        if self.current_index < 0 or self._unsupported:
            return
        self.set_rows([*self.rows(), ConditionClause('energy', '<', '20')])
        self.conditions.setCurrentCell(self.conditions.rowCount() - 1, 0)
        self.update_summary()

    def remove_condition(self):
        index = self.conditions.currentRow()
        if index >= 0 and not self._unsupported:
            rows = list(self.rows())
            rows.pop(index)
            self.set_rows(rows)
            self.update_summary()

    def move_condition(self, delta):
        index = self.conditions.currentRow()
        target = index + delta
        if self._unsupported or index < 0 or not 0 <= target < self.conditions.rowCount():
            return
        rows = list(self.rows())
        rows[index], rows[target] = rows[target], rows[index]
        self.set_rows(rows)
        self.conditions.setCurrentCell(target, 0)
        self.update_summary()

    def apply_conditions(self):
        try:
            if self._fatal:
                return
            self.save_current()
        except Exception as error:
            self.error.setText(str(error))
        else:
            self.result_params = deepcopy(self.draft_params)
            self.accept()
