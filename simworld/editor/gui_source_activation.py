"""Review exact saved Python and retained buffer text before explicit activation."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QPlainTextEdit,
                               QPushButton, QSplitter, QVBoxLayout, QWidget)
from .gui_keyboard import mark_default_button


class SourceActivationDialog(QDialog):
    """Collect a choice; the shared desktop performs all fresh validation."""

    def __init__(self, desktop, plan, draft=None, parent=None):
        super().__init__(desktop.main if parent is None else parent)
        self.desktop, self.plan, self.draft = desktop, plan, draft
        self.choice = 'cancel'
        self.draft_text = draft.text if draft is not None else None
        self.draft_pending = bool(draft is not None and draft.pending)
        self.setWindowTitle('Review Python activation — ' + plan.plugin)
        self.resize(1080, 760)
        layout = QVBoxLayout(self)
        self.warning_label = QLabel(
            'Reload executes trusted Python, including its module and setup code. '
            'Registration rollback cannot undo arbitrary in-place world mutations or external Python effects. '
            'Component-class replacement or removed systems clear incompatible scene Undo/Redo; '
            'pending scene drafts are retained and checked for conflicts.')
        self.warning_label.setTextFormat(Qt.TextFormat.PlainText)
        self.warning_label.setWordWrap(True)
        layout.addWidget(self.warning_label)
        applied = plan.applied_digest or ('unavailable' if plan.is_loaded else 'not activated')
        relation = ('The reviewed saved file matches applied source.'
                    if plan.applied_digest == plan.disk_digest else
                    'The reviewed saved file differs from applied source.' if plan.is_loaded else
                    'This plugin has not been activated in this document.')
        self.identity_label = QLabel(
            f'{plan.path}\nPlugin: {plan.plugin}\n'
            f'Reviewed saved SHA-256: {plan.disk_digest}\n'
            f'Applied SHA-256: {applied}\n{relation}')
        self.identity_label.setObjectName('source_activation_identity')
        self.identity_label.setTextFormat(Qt.TextFormat.PlainText)
        self.identity_label.setWordWrap(True)
        self.identity_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.identity_label)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        saved = QWidget()
        saved_layout = QVBoxLayout(saved)
        saved_layout.setContentsMargins(0, 0, 0, 0)
        saved_layout.addWidget(QLabel('Reviewed saved disk source'))
        self.saved_text = QPlainTextEdit(plan.disk_text)
        self.saved_text.setObjectName('source_activation_saved')
        self.saved_text.setReadOnly(True)
        saved_layout.addWidget(self.saved_text, 1)
        splitter.addWidget(saved)
        pending = QWidget()
        pending_layout = QVBoxLayout(pending)
        pending_layout.setContentsMargins(0, 0, 0, 0)
        pending_layout.addWidget(QLabel('Unsaved buffer — retained when reloading saved disk'))
        self.pending_text = QPlainTextEdit(self.draft_text or '')
        self.pending_text.setObjectName('source_activation_pending')
        self.pending_text.setReadOnly(True)
        pending_layout.addWidget(self.pending_text, 1)
        splitter.addWidget(pending)
        pending.setVisible(self.draft_pending)
        layout.addWidget(splitter, 1)
        self.buffer_label = QLabel(
            'Save and Reload writes the exact reviewed buffer before activating it. '
            'Reload reviewed saved disk keeps unsaved buffer text and activates only the saved version.'
            if self.draft_pending else
            'Reload activates only the reviewed saved version. Saving a scene does not activate Python.')
        self.buffer_label.setWordWrap(True)
        self.buffer_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.buffer_label)
        buttons = QHBoxLayout()
        self.save_reload_button = QPushButton('Save and Reload')
        self.save_reload_button.setObjectName('source_activation_save_reload')
        self.save_reload_button.setVisible(self.draft_pending)
        self.save_reload_button.clicked.connect(lambda: self.choose('save'))
        self.reload_button = QPushButton('Reload reviewed saved disk')
        self.reload_button.setObjectName('source_activation_reload_disk')
        self.reload_button.clicked.connect(lambda: self.choose('disk'))
        self.cancel_button = QPushButton('Cancel')
        self.cancel_button.setObjectName('source_activation_cancel')
        mark_default_button(self.cancel_button)
        self.cancel_button.clicked.connect(self.reject)
        buttons.addWidget(self.save_reload_button)
        buttons.addWidget(self.reload_button)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        layout.addLayout(buttons)

    def choose(self, choice):
        self.choice = choice
        self.accept()
