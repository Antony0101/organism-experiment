"""Review clipboard component data before a single validated paste."""
from copy import deepcopy
import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QPlainTextEdit, QPushButton

from ..registry import COMPONENTS
from .errors import ValidationError
from .fields import widget_kind
from .selection_tools import _equal


def clipboard_document_id(desktop):
    return f'{desktop.controller.document_token}:{desktop.controller.epoch}'


class ComponentPasteDialog(QDialog):
    def __init__(self, desktop, entity, component, text, parent=None):
        super().__init__(parent or desktop.main)
        self.desktop, self.entity, self.component, self.text = desktop, entity, component, text
        self.world, self.epoch = desktop.session.world, desktop.controller.epoch
        self.instance = self.world.get(entity, component)
        self.cls = COMPONENTS.get(component).cls
        self.keys = tuple(field.name for field in COMPONENTS.get(component).fields
                          if field.serialize and widget_kind(field) != 'readonly')
        self.base = deepcopy({key: getattr(self.instance, key) for key in self.keys})
        self.setWindowTitle(f'Paste {component} data into entity {entity}')
        self.resize(690, 480)
        layout = QVBoxLayout(self)
        note = QLabel('Paste changes existing editable fields in one undoable edit. Runtime caches and readonly fields '
                      'are excluded. References are cleared by default; preserving references requires the same '
                      'document and live full IDs. Clearing Parent removes the Parent component.')
        note.setWordWrap(True)
        layout.addWidget(note)
        self.reference_policy = QComboBox()
        self.reference_policy.addItem('Clear all entity references (0)', 'clear')
        self.reference_policy.addItem('Preserve live references in this document', 'preserve')
        layout.addWidget(self.reference_policy)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setObjectName('component_paste_preview')
        self.preview.setPlainText(text)
        layout.addWidget(self.preview, 1)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setStyleSheet('color: #b42a24')
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        self.cancel_button, self.apply_button = QPushButton('Cancel'), QPushButton('Paste component data')
        self.cancel_button.clicked.connect(self.reject)
        self.apply_button.clicked.connect(self.apply_changes)
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.apply_button)
        layout.addLayout(buttons)
        try:
            from .component_clipboard import parse_component_data
            self.preview.setPlainText(json.dumps(parse_component_data(text, component), indent=2, ensure_ascii=False))
        except Exception:
            pass  # Validation below keeps malformed clipboard text visible with its error.
        self.reference_policy.currentIndexChanged.connect(self.validate)
        self.validate()

    def command(self):
        from .component_clipboard import paste_component_command
        return paste_component_command(self.world, self.entity, self.component, self.text,
                                       clipboard_document_id(self.desktop),
                                       reference_policy=self.reference_policy.currentData())

    def validate(self, *args):
        try:
            self.command()
        except Exception as error:
            self.error.setText(str(error))
            self.apply_button.setEnabled(False)
        else:
            self.error.clear()
            self.apply_button.setEnabled(self.desktop.session.mode == 'edit')

    def apply_changes(self):
        def apply():
            session = self.desktop.session
            if (session.mode != 'edit' or session.world is not self.world
                    or self.desktop.controller.epoch != self.epoch
                    or not self.world.is_alive(self.entity)
                    or self.world.get(self.entity, self.component) is not self.instance
                    or COMPONENTS.get(self.component).cls is not self.cls
                    or not _equal({key: getattr(self.instance, key) for key in self.keys}, self.base)):
                raise ValidationError('Paste target/base changed. Cancel and copy/reopen current component data.')
            prefix = f'entity.{self.entity}.{self.component}.'
            if any(key.startswith(prefix) and row.pending for key, row in self.desktop.drafts.items()):
                raise ValidationError('Apply or discard this component draft before pasting.')
            session.execute(self.command())
        self.desktop.call(apply)
        if self.desktop.last_error:
            self.error.setText(self.desktop.last_error)
        else:
            self.accept()
