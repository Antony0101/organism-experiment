"""Modeless project-plugin buffers with separate Save and reviewed activation."""
from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import QDialog, QHBoxLayout, QGridLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from .errors import ValidationError
from .gui_keyboard import mark_default_button
from .gui_layout import scroll_content


class SourceConflictDialog(QDialog):
    """Review one captured disk version; actions retain its exact digest."""

    def __init__(self, draft, status, parent=None):
        super().__init__(parent)
        self.reviewed_status, self.choice = status, 'cancel'
        self.setWindowTitle('Review externally changed Python file')
        self.resize(950, 700)
        layout = QVBoxLayout(self)
        note = QLabel('This file changed since the buffer was opened or saved. Review this disk version before '
                      'replacing either the buffer or the file. Each action rechecks the reviewed version.')
        note.setWordWrap(True)
        layout.addWidget(note)
        self.digest_label = QLabel(f'{draft.path}\nReviewed disk SHA-256: {status.disk_digest}')
        self.digest_label.setTextFormat(Qt.TextFormat.PlainText)
        self.digest_label.setWordWrap(True)
        layout.addWidget(self.digest_label)
        self.disk_text = QPlainTextEdit(status.disk_text or status.disk_error or '')
        self.disk_text.setObjectName('source_reviewed_disk')
        self.disk_text.setReadOnly(True)
        layout.addWidget(self.disk_text, 1)
        buttons = QHBoxLayout()
        self.reload_button = QPushButton('Use reviewed disk')
        self.reload_button.setToolTip('Discard this buffer text and use the reviewed disk version. Running code stays unchanged.')
        self.overwrite_button = QPushButton('Overwrite reviewed file')
        self.overwrite_button.setToolTip('Check buffer syntax, then replace exactly the reviewed disk version. Running code stays unchanged.')
        self.cancel_button = QPushButton('Cancel')
        mark_default_button(self.cancel_button)
        self.reload_button.clicked.connect(lambda: self.choose('reload'))
        self.overwrite_button.clicked.connect(lambda: self.choose('overwrite'))
        self.cancel_button.clicked.connect(self.reject)
        buttons.addWidget(self.reload_button)
        buttons.addWidget(self.overwrite_button)
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        layout.addLayout(buttons)

    def choose(self, choice):
        self.choice = choice
        self.accept()


class SourceDraftDialog(QDialog):
    """Keep text and local text Undo while the desktop retains this buffer."""

    def __init__(self, desktop, draft, parent=None):
        super().__init__(parent or desktop.main)
        self.desktop, self.draft = desktop, draft
        self.setWindowTitle('Python source buffer — ' + draft.plugin)
        self.setModal(False)
        self.resize(980, 760)
        outer = QVBoxLayout(self)
        body = QWidget()
        layout = QVBoxLayout(body)
        self.content_scroll = scroll_content(body, name='source_buffer_content')
        outer.addWidget(self.content_scroll)
        self.path_label = QLabel(str(draft.path))
        self.path_label.setObjectName('source_draft_path')
        self.path_label.setTextFormat(Qt.TextFormat.PlainText)
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.path_label.setWordWrap(True)
        layout.addWidget(self.path_label)
        note = QLabel('This detached Python buffer is separate from the authored scene. '
                      'Typing changes no file or running code. The simulation uses the applied version.')
        note.setWordWrap(True)
        layout.addWidget(note)
        self.status_label = QLabel()
        self.status_label.setObjectName('source_draft_status')
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        self.reason_label = QLabel()
        self.reason_label.setObjectName('source_draft_reason')
        self.reason_label.setTextFormat(Qt.TextFormat.PlainText)
        self.reason_label.setWordWrap(True)
        self.reason_label.setStyleSheet('color: #924f16')
        layout.addWidget(self.reason_label)
        self.editor = QPlainTextEdit()
        self.editor.setObjectName('source_draft_editor')
        self.editor.setAccessibleName('Python source buffer for ' + draft.plugin)
        self.editor.setPlainText(draft.text)
        layout.addWidget(self.editor, 1)
        self.identity_label = QLabel()
        self.identity_label.setObjectName('source_draft_identities')
        self.identity_label.setTextFormat(Qt.TextFormat.PlainText)
        self.identity_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.identity_label.setWordWrap(True)
        layout.addWidget(self.identity_label)
        self.action_error = QLabel()
        self.action_error.setTextFormat(Qt.TextFormat.PlainText)
        self.action_error.setWordWrap(True)
        self.action_error.setStyleSheet('color: #b42a24')
        self.action_error.hide()
        layout.addWidget(self.action_error)
        self.syntax_label = QLabel()
        self.syntax_label.setObjectName('source_syntax_result')
        self.syntax_label.setTextFormat(Qt.TextFormat.PlainText)
        self.syntax_label.setWordWrap(True)
        self.syntax_label.hide()
        layout.addWidget(self.syntax_label)
        self.message_label = QLabel()
        self.message_label.setTextFormat(Qt.TextFormat.PlainText)
        self.message_label.setWordWrap(True)
        self.message_label.hide()
        layout.addWidget(self.message_label)
        buttons = QGridLayout()
        self.check_button = QPushButton('Check syntax')
        self.check_button.setObjectName('source_draft_check')
        self.check_button.clicked.connect(self.check_syntax)
        self.save_button = QPushButton('Save source')
        self.save_button.setObjectName('source_draft_save')
        self.save_button.clicked.connect(self.save)
        self.reload_button = QPushButton('Reload plugin…')
        self.reload_button.setObjectName('source_draft_reload')
        self.reload_button.clicked.connect(self.reload_plugin)
        self.external_button = QPushButton('Open file in external editor')
        self.external_button.setObjectName('source_draft_external')
        self.external_button.clicked.connect(self.open_external)
        self.discard_button = QPushButton('Discard buffer')
        self.discard_button.setObjectName('source_draft_discard')
        self.discard_button.clicked.connect(lambda: desktop.discard_source_draft(self.draft))
        self.hide_button = QPushButton('Hide buffer')
        self.hide_button.setObjectName('source_draft_hide')
        self.hide_button.clicked.connect(self.hide)
        for index, button in enumerate((self.check_button, self.save_button, self.reload_button,
                                        self.external_button, self.discard_button, self.hide_button)):
            buttons.addWidget(button, index // 2, index % 2)
        layout.addLayout(buttons)
        self.save_shortcut = QShortcut(QKeySequence(QKeySequence.StandardKey.Save), self)
        self.save_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self.save_shortcut.activated.connect(self.save)
        self.editor.textChanged.connect(self.text_changed)
        self.refresh_state()

    def text_changed(self):
        status = self.draft.status(self.desktop.session)
        if not status.editable:
            self.refresh_state(status)
            return
        self.draft.text = self.editor.toPlainText()
        self.action_error.clear()
        self.action_error.hide()
        self.syntax_label.clear()
        self.syntax_label.hide()
        self.message_label.clear()
        self.message_label.hide()
        # File-buffer edits are deliberately outside Desktop.call: they must
        # not seal or append scene command history.
        self.desktop.source_drafts_changed()

    def refresh_state(self, status=None):
        status = self.draft.status(self.desktop.session) if status is None else status
        if self.editor.toPlainText() != self.draft.text:
            blocker = QSignalBlocker(self.editor)
            self.editor.setPlainText(self.draft.text)
            del blocker
        self.editor.setReadOnly(not status.editable)
        buffer = 'unsaved changes' if self.draft.pending else 'matches baseline'
        if status.disk_error:
            disk = 'unavailable: ' + status.disk_error
        else:
            disk = 'changed externally' if status.disk_changed else 'matches baseline'
        if status.applied_digest is None:
            applied = 'identity unavailable'
        else:
            applied = 'differs from disk' if status.saved_differs_from_applied else 'matches disk'
        self.status_label.setText(f'Buffer: {buffer}\nDisk: {disk}\nApplied code: {applied}')
        self.reason_label.setText('Read-only: ' + status.reason if not status.editable else '')
        self.reason_label.setVisible(not status.editable)
        self.identity_label.setText(
            f'Buffer SHA-256: {status.draft_digest}\n'
            f'Disk SHA-256: {status.disk_digest or "unavailable"}\n'
            f'Applied SHA-256: {status.applied_digest or "unavailable"}\n'
            f'Buffer baseline SHA-256: {status.base_digest}')
        self.external_button.setEnabled(status.editable)
        self.check_button.setEnabled(status.editable)
        self.save_button.setEnabled(status.editable)
        self.reload_button.setEnabled(status.editable)
        self.save_shortcut.setEnabled(status.editable)
        self.external_button.setToolTip(status.reason if not status.editable else
                                       'Open the owned disk file. This does not save the buffer or reload code.')
        self.setWindowTitle('Python source buffer — ' + self.draft.plugin
                            + (' *' if self.draft.pending else '')
                            + (' — read-only' if not status.editable else ''))
        return status

    def show_error(self, error):
        self.action_error.setText(str(error))
        self.action_error.show()
        self.message_label.hide()
        self.show()
        self.raise_()
        self.activateWindow()

    def check_syntax(self):
        try:
            status = self.refresh_state()
            if not status.editable:
                raise ValidationError(status.reason)
            self.draft.check_syntax()
        except ValidationError as error:
            self.syntax_label.setStyleSheet('color: #b42a24')
            self.syntax_label.setText(str(error))
            self.syntax_label.show()
            return False
        self.syntax_label.setStyleSheet('color: #286b33')
        self.syntax_label.setText(f'{self.draft.path}: syntax valid. Python was not executed.')
        self.syntax_label.show()
        return True

    def review_conflict(self, status):
        self.conflict_dialog = SourceConflictDialog(self.draft, status, self)
        self.conflict_dialog.exec()
        return self.conflict_dialog.choice

    def save(self):
        """Save or explicitly resolve this buffer; failures keep Quit open."""
        try:
            if self.desktop.controller._busy:
                raise ValidationError('Another desktop operation is in progress. Try Save source after it finishes.')
            status = self.refresh_state()
            if not status.editable:
                raise ValidationError(status.reason)
            if status.disk_changed:
                choice = self.review_conflict(status)
                if choice == 'cancel':
                    return False
                current = self.refresh_state()
                if not current.editable:
                    raise ValidationError(current.reason)
                if self.desktop.controller._busy:
                    raise ValidationError('Another desktop operation is in progress. Try Save source after it finishes.')
                if choice == 'reload':
                    self.draft.reload_disk(expected_review_digest=status.disk_digest)
                    message = 'Buffer replaced with the reviewed disk version. No code was executed.'
                else:
                    self.draft.save(self.desktop.session, overwrite_expected_digest=status.disk_digest)
                    message = f'Saved source file: {self.draft.path}. No code was executed.'
            else:
                self.draft.save(self.desktop.session)
                message = f'Saved source file: {self.draft.path}. No code was executed.'
            self.action_error.clear()
            self.action_error.hide()
            self.message_label.setText(message)
            self.message_label.show()
            self.desktop.source_drafts_changed()
            return True
        except (OSError, ValidationError) as error:
            self.show_error(error)
            self.refresh_state()
            return False

    def open_external(self):
        try:
            status = self.refresh_state()
            if not status.editable:
                raise ValidationError(status.reason)
            path = self.draft.owned_path(self.desktop.session)
            if path != self.draft.path:
                raise ValidationError('The plugin source path changed. Reopen the current owned file.')
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                raise ValidationError('No external editor accepted this source file.')
            self.action_error.clear()
            self.action_error.hide()
        except (OSError, ValidationError) as error:
            self.action_error.setText(str(error))
            self.action_error.show()

    def reload_plugin(self):
        try:
            status = self.refresh_state()
            if not status.editable:
                raise ValidationError(status.reason)
            if self.desktop.controller._busy:
                raise ValidationError('Another desktop operation is in progress. Try Reload after it finishes.')
            result = self.desktop.activate_plugin(self.draft.plugin, path=self.draft.path, draft=self.draft)
        except (OSError, ValidationError) as error:
            self.show_error(error)
            return False
        self.refresh_state()
        if result:
            self.action_error.clear()
            self.action_error.hide()
            self.message_label.setText(self.desktop.activation_message)
            self.message_label.show()
        elif self.desktop.last_error:
            self.show_error(self.desktop.last_error)
        return bool(result)

    def reject(self):
        """Escape hides the retained buffer just like its explicit Hide action."""
        self.hide()

    def closeEvent(self, event):
        self.hide()
        event.accept()
