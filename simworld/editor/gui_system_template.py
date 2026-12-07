"""Review a detached system template before creating one owned source file."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPlainTextEdit, QPushButton,
                               QVBoxLayout)

from .errors import EditorError, ValidationError
from .system_templates import prepare_system_template, suggest_system_name


class SystemTemplateDialog(QDialog):
    """Creating a file never registers or executes its Python code."""

    def __init__(self, desktop, parent=None):
        super().__init__(desktop.main if parent is None else parent)
        self.desktop = desktop
        self.document_id = desktop.session.document_id
        project = desktop.session.project
        self.project_root = project.root if project is not None else None
        self.plan = None
        self.created_plan = self.created_path = self.created_plugin = None
        self.setWindowTitle('Create a custom system file')
        self.resize(880, 680)
        layout = QVBoxLayout(self)
        note = QLabel('Review a new project plugin file. Create writes only this file; '
                      'registration and execution require an explicit Reload. '
                      'The created source opens in a separate editable buffer.')
        note.setWordWrap(True)
        layout.addWidget(note)
        form = QFormLayout()
        self.name_input = QLineEdit()
        self.name_input.setObjectName('system_template_name')
        self.stage_input = QComboBox()
        self.stage_input.setObjectName('system_template_stage')
        self.stage_input.addItems(desktop.session.world.scheduler.stages)
        self.stage_input.setCurrentText('update')
        form.addRow('System / plugin name', self.name_input)
        form.addRow('Existing stage', self.stage_input)
        layout.addLayout(form)
        self.path_label = QLabel()
        self.path_label.setTextFormat(Qt.TextFormat.PlainText)
        self.path_label.setWordWrap(True)
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.path_label)
        layout.addWidget(QLabel('Source preview — default order 50; every 1 tick'))
        self.source_preview = QPlainTextEdit()
        self.source_preview.setObjectName('system_template_source_preview')
        self.source_preview.setReadOnly(True)
        layout.addWidget(self.source_preview, 1)
        self.error_label = QLabel()
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet('color: #b42a24')
        layout.addWidget(self.error_label)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.create_button = QPushButton('Create file')
        self.create_button.setObjectName('system_template_create')
        self.cancel_button = QPushButton('Cancel')
        self.cancel_button.setObjectName('system_template_cancel')
        buttons.addWidget(self.create_button)
        buttons.addWidget(self.cancel_button)
        layout.addLayout(buttons)
        self.create_button.clicked.connect(self.create)
        self.cancel_button.clicked.connect(self.reject)
        self.name_input.textChanged.connect(self.refresh_preview)
        self.stage_input.currentTextChanged.connect(self.refresh_preview)
        try:
            self.name_input.setText(suggest_system_name(desktop.session))
        except EditorError as error:
            self.error_label.setText(str(error))
        self.refresh_preview()

    def require_current(self):
        session = self.desktop.session
        project = session.project
        if session.document_id != self.document_id:
            raise ValidationError('The document changed. Reopen Create custom system for the current document.')
        if project is None or self.project_root is None:
            raise ValidationError('Open a project before creating a custom system file.')
        if project.root != self.project_root:
            raise ValidationError('The project changed. Reopen Create custom system for the current project.')
        if session.mode != 'edit':
            raise ValidationError('Stop / Restore before creating a custom system file.')
        if self.desktop.controller._busy:
            raise ValidationError('Another desktop operation is in progress. Try Create after it finishes.')

    def refresh_preview(self, *unused):
        self.plan = None
        try:
            self.require_current()
            plan = prepare_system_template(self.desktop.session, self.name_input.text(),
                                           stage=self.stage_input.currentText())
        except (EditorError, OSError) as error:
            self.error_label.setText(str(error))
            self.create_button.setEnabled(False)
            return None
        self.plan = plan
        self.path_label.setText(str(plan.path))
        self.source_preview.setPlainText(plan.source)
        self.error_label.clear()
        self.create_button.setEnabled(True)
        return plan

    def create(self):
        if self.created_plan is not None:
            return True
        try:
            self.require_current()
            if self.plan is None:
                raise ValidationError(self.error_label.text() or 'Review a valid system template before creating the file.')
            # Publish exactly the candidate displayed in the preview. A changed
            # directory, stage or target must reject instead of changing it.
            self.plan.validate_current(self.desktop.session)
            path = self.plan.publish(self.desktop.session)
        except (EditorError, OSError) as error:
            self.error_label.setText(str(error))
            return False
        self.created_plan, self.created_path = self.plan, path
        self.created_plugin = self.plan.plugin
        super().accept()
        return True

    def accept(self):
        self.create()
