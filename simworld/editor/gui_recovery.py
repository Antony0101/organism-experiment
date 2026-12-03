"""Native recovery catalog; inspecting a row never loads executable code."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QTreeWidget, QTreeWidgetItem
from PySide6.QtWidgets import QLabel, QPushButton, QPlainTextEdit, QHeaderView


class RecoveryDialog(QDialog):
    def __init__(self, desktop):
        super().__init__(desktop.main)
        self.desktop = desktop
        self.setWindowTitle('Recover interrupted editing')
        self.resize(1000, 580)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('Recovery captures contain authored data. Review code and resource limitations below.'))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(['Scene / document ID', 'Captured (UTC)', 'Source', 'Project', 'Status'])
        self.tree.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        header = self.tree.header()
        header.setStretchLastSection(False)
        for column, width in ((0, 230), (1, 190), (4, 80)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
            self.tree.setColumnWidth(column, width)
        for column in (2, 3):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.tree)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        layout.addWidget(self.details)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        buttons = QHBoxLayout()
        self.refresh_button = QPushButton('Refresh')
        self.keep_button = QPushButton('Keep for later')
        self.restore_button = QPushButton('Restore selected')
        self.dismiss_button = QPushButton('Dismiss selected')
        buttons.addWidget(self.restore_button)
        buttons.addWidget(self.dismiss_button)
        buttons.addWidget(self.refresh_button)
        buttons.addWidget(self.keep_button)
        layout.addLayout(buttons)
        self.refresh_button.clicked.connect(self.refresh)
        self.keep_button.clicked.connect(self.reject)
        self.restore_button.clicked.connect(self.restore)
        self.dismiss_button.clicked.connect(self.dismiss)
        self.tree.currentItemChanged.connect(self.selected)
        self.refresh()

    def refresh(self):
        self.tree.clear()
        try:
            for entry in self.desktop.autosave.store.discover():
                row = QTreeWidgetItem([f'{entry.scene_name} [{entry.document_id[:8]}]', entry.captured_at,
                                       entry.source_path or '(untitled)', entry.project_root or '(standalone)', entry.status])
                row.setData(0, Qt.ItemDataRole.UserRole, entry)
                for column in range(5):
                    row.setToolTip(column, row.text(column))
                self.tree.addTopLevelItem(row)
            self.message.setText('Select a capture to inspect its coverage.' if self.tree.topLevelItemCount() else 'No recovery captures found.')
            if self.tree.topLevelItemCount():
                self.tree.setCurrentItem(self.tree.topLevelItem(0))
        except Exception as error:
            self.message.setText(str(error))

    def selected(self, current, previous=None):
        entry = current.data(0, Qt.ItemDataRole.UserRole) if current else None
        self.details.setPlainText('\n'.join([
            f'Scene: {entry.scene_name}', f'Document: {entry.document_id}',
            f'Captured (UTC): {entry.captured_at}', f'Source: {entry.source_path or "(untitled)"}',
            f'Project: {entry.project_root or "(standalone)"}', '', *entry.diagnostics]) if entry else '')
        self.restore_button.setEnabled(entry is not None and entry.status == 'valid')
        self.dismiss_button.setEnabled(entry is not None and entry.status == 'valid')

    def restore(self):
        row = self.tree.currentItem()
        if row:
            entry = row.data(0, Qt.ItemDataRole.UserRole)
            if self.desktop.document_action('restore', (entry.document_id, entry.bundle_id), _from_recovery=True):
                self.accept()
            else:
                self.message.setText(self.desktop.last_error or 'Restore canceled; capture retained.')

    def dismiss(self):
        row = self.tree.currentItem()
        if row:
            entry = row.data(0, Qt.ItemDataRole.UserRole)
            try:
                self.desktop.autosave.store.dismiss(entry.document_id, entry.bundle_id)
                self.refresh()
            except Exception as error:
                self.message.setText(str(error))
