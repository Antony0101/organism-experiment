"""Modeless project navigation sharing the desktop document replacement policy."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QTreeWidget,
                              QTreeWidgetItem, QPushButton, QPlainTextEdit, QHeaderView)

from .project_browser import ProjectEntry, project_entries, entry_details


class ProjectBrowser(QDialog):
    def __init__(self, desktop):
        super().__init__(desktop.main)
        self.desktop = desktop
        self._root = None
        self.setWindowTitle('Simworld — Project browser')
        self.resize(950, 600)
        layout = QVBoxLayout(self)
        self.identity = QLabel()
        self.identity.setWordWrap(True)
        self.identity.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.identity)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(['Name', 'Type', 'Project path', 'Status'])
        self.tree.header().setStretchLastSection(False)
        for column, width in ((0, 210), (1, 80), (3, 160)):
            self.tree.header().setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
            self.tree.setColumnWidth(column, width)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.tree, 2)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        layout.addWidget(self.details, 1)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.message)
        buttons = QHBoxLayout()
        self.open_button = QPushButton('Open selected scene')
        self.refresh_button = QPushButton('Refresh files')
        self.project_button = QPushButton('Open project…')
        self.close_button = QPushButton('Close browser')
        for button in (self.open_button, self.refresh_button, self.project_button, self.close_button):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.open_button.clicked.connect(self.open_selected)
        self.refresh_button.clicked.connect(self.refresh)
        self.project_button.clicked.connect(self.open_project)
        self.close_button.clicked.connect(self.close)
        self.tree.currentItemChanged.connect(self.selected)
        self.tree.itemDoubleClicked.connect(lambda item, column: self.open_selected())
        self.refresh()

    def current_entry(self):
        row = self.tree.currentItem()
        return row.data(0, Qt.ItemDataRole.UserRole) if row else None

    def sync_project(self, topics=()):
        project = self.desktop.session.project
        if (self._root != (project.root if project else None) or 'scene' in topics
                or ('save' in topics and self.desktop.session.save_outcome['state'] == 'saved')):
            self.refresh()

    def refresh(self):
        selected = self.current_entry()
        project = self.desktop.session.project
        root = project.root if project else None
        previous_root, self._root = self._root, root
        self.tree.blockSignals(True)
        self.tree.clear()
        try:
            entries = project_entries(project) if project else []
            if selected and root == previous_root and selected.key not in [entry.key for entry in entries]:
                entries.append(ProjectEntry(selected.kind, selected.relative_path, selected.path, 'Missing; refresh or locate the file'))
            for entry in entries:
                row = QTreeWidgetItem([entry.path.name, entry.kind.title(), entry.relative_path, entry.status])
                row.setData(0, Qt.ItemDataRole.UserRole, entry)
                for column in range(4):
                    row.setToolTip(column, str(entry.path) if column in (0, 2) else row.text(column))
                self.tree.addTopLevelItem(row)
                if selected and entry.key == selected.key and root == previous_root:
                    self.tree.setCurrentItem(row)
            if self.tree.currentItem() is None and entries:
                self.tree.setCurrentItem(self.tree.topLevelItem(0))
            self.identity.setText(f'{project.name}\n{root}' if project else 'No project is open.')
            self.message.setText(('Project folder is missing. Locate it with Open project.' if not root.is_dir() else
                                  f'{len(entries)} files. Select a scene to open it; other entries show their location and purpose.')
                                 if root else 'Open a project to browse scenes, prefabs, schemas and plugins.')
        except OSError as error:
            self.message.setText(f'Cannot list project files: {error}')
        finally:
            self.tree.blockSignals(False)
        self.selected()

    def selected(self, *args):
        entry = self.current_entry()
        self.details.setPlainText(entry_details(entry) if entry else '')
        self.open_button.setEnabled(bool(entry and entry.can_open))

    def open_selected(self):
        entry = self.current_entry()
        if not entry or not entry.can_open:
            self.message.setText('Select an available scene file. Other file types are listed for inspection.')
            return False
        if not entry.path.is_file():
            self.message.setText(f'File is missing: {entry.path}. Refresh files or locate the project.')
            return False
        if not entry.path.resolve().is_relative_to(self._root):
            self.message.setText(f'File now points outside this project: {entry.path}. Refresh files.')
            return False
        opened = self.desktop.document_action('open', entry.path)
        self.message.setText(f'Opened {entry.relative_path}.' if opened else
                             self.desktop.last_error or 'Open canceled; current scene retained.')
        return opened

    def open_project(self):
        opened = self.desktop.document_action('open_project')
        if opened:
            self.refresh()
        else:
            self.message.setText(self.desktop.last_error or 'Open project canceled.')
        return opened
