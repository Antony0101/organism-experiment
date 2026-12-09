"""One detached common-field draft for an explicitly captured selection."""
from copy import deepcopy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton

from ..registry import COMPONENTS
from .desktop_model import value_text, parse_value
from .errors import ValidationError
from .selection_tools import _equal
from .gui_help import set_help
from .help_content import COMPONENT_FIELDS, format_help


class MultiFieldDialog(QDialog):
    def __init__(self, desktop, field, parent=None):
        super().__init__(parent or desktop.main)
        self.desktop, self.field = desktop, field
        self.world, self.epoch = desktop.session.world, desktop.controller.epoch
        self.entities = tuple(desktop.session.selection)
        self.instances = tuple(self.world.get(entity, field.component) for entity in self.entities)
        self.cls = COMPONENTS.get(field.component).cls
        self.base = tuple(deepcopy(getattr(instance, field.name)) for instance in self.instances)
        self.setWindowTitle(f'Edit {field.component}.{field.name} on {len(self.entities)} entities')
        self.resize(650, 230)
        layout = QVBoxLayout(self)
        targets = QLabel('Selected full IDs: ' + ', '.join(map(str, self.entities)))
        targets.setWordWrap(True)
        layout.addWidget(targets)
        self.hint = QLabel(f'Type: {field.info.type} · min: {field.info.min} · max: {field.info.max}\n'
                           + field.info.tooltip + '\nOne Apply changes every listed entity; one Undo restores all values.')
        self.hint.setWordWrap(True)
        self.hint.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.hint)
        self.input = QLineEdit('' if field.mixed else value_text(field.kind, field.value))
        self.input.setObjectName('multi_field_value')
        self.input.setPlaceholderText('Mixed values — enter the value for every selected entity')
        purpose = COMPONENT_FIELDS.get((field.component, field.name), 'Common component field on every captured selected entity.')
        set_help(self.input, purpose + '\n' + format_help(field.kind, field.info, field.info.meta.get('choices', ())) +
                 '\nApply to all or Enter validates every captured target and commits one atomic undoable edit. Cancel leaves the selected values unchanged. Save the scene/project separately.')
        layout.addWidget(self.input)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setStyleSheet('color: #b42a24')
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        self.cancel_button, self.apply_button = QPushButton('Cancel'), QPushButton('Apply to all')
        self.cancel_button.clicked.connect(self.reject)
        self.apply_button.clicked.connect(self.apply_changes)
        self.apply_button.setEnabled(desktop.session.mode == 'edit' and field.kind != 'readonly')
        self.input.returnPressed.connect(self.apply_changes)
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.apply_button)
        layout.addLayout(buttons)

    def apply_changes(self):
        def apply():
            session, field = self.desktop.session, self.field
            if (session.mode != 'edit' or session.world is not self.world
                    or self.desktop.controller.epoch != self.epoch
                    or tuple(session.selection) != self.entities
                    or COMPONENTS.get(field.component).cls is not self.cls):
                raise ValidationError('Selection or document changed. Cancel and reopen this field edit.')
            for entity, instance, base in zip(self.entities, self.instances, self.base):
                if (not self.world.is_alive(entity) or self.world.get(entity, field.component) is not instance
                        or not _equal(getattr(instance, field.name), base)):
                    raise ValidationError(f'Entity {entity} target/base changed. Cancel and reopen this field edit.')
                key = f'entity.{entity}.{field.component}.{field.name}'
                if key in self.desktop.drafts and self.desktop.drafts[key].pending:
                    raise ValidationError('Apply or discard the existing field draft before editing this selection.')
            if field.kind == 'choice':
                choices = field.info.meta.get('choices', ())
                matching = [value for value in choices if str(value) == self.input.text()]
                if len(matching) != 1:
                    raise ValidationError(f'Choose one of {choices!r}.')
                value = matching[0]
            else:
                value = parse_value(field.kind, self.input.text())
            from .commands_inspector import MultiSetFields
            session.execute(MultiSetFields(self.world, self.entities, field.component, {field.name: value}))
        self.desktop.call(apply)
        if self.desktop.last_error:
            self.error.setText(self.desktop.last_error)
        else:
            self.accept()
