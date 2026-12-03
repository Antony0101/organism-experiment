"""Keyboard command search; selecting an action never bypasses its normal guard."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QLineEdit, QTreeWidget, QTreeWidgetItem, QLabel, QPushButton
from .editor_actions import search_actions, action_state


class ActionSearchDialog(QDialog):
    def __init__(self, desktop):
        super().__init__(desktop.main)
        self.desktop = desktop
        self.action_id = None
        self.setWindowTitle('Search editor actions')
        self.resize(750, 480)
        layout = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText('Type a command, shortcut or topic…')
        layout.addWidget(self.search)
        self.results = QTreeWidget()
        self.results.setHeaderLabels(['Action', 'Shortcut', 'Availability'])
        self.results.setColumnWidth(0, 270)
        self.results.setColumnWidth(1, 140)
        layout.addWidget(self.results, 1)
        self.details = QLabel()
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.details)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.run_button = QPushButton('Run selected action')
        layout.addWidget(self.run_button)
        self.search.textChanged.connect(self.refresh_results)
        self.search.returnPressed.connect(self.invoke_selected)
        self.results.itemActivated.connect(lambda *args: self.invoke_selected())
        self.results.currentItemChanged.connect(lambda *args: self.describe())
        self.run_button.clicked.connect(self.invoke_selected)
        self.refresh_results()
        self.search.setFocus()

    def refresh_results(self, *args):
        old = self.results.currentItem()
        identity = old.data(0, Qt.ItemDataRole.UserRole) if old else None
        self.results.clear()
        for spec in search_actions(self.search.text(), self.desktop.action_catalog):
            state = action_state(spec, self.desktop.session)
            row = QTreeWidgetItem([spec.label, spec.shortcut, 'Available' if state.enabled else state.reason])
            row.setData(0, Qt.ItemDataRole.UserRole, spec.id)
            self.results.addTopLevelItem(row)
            if spec.id == identity:
                self.results.setCurrentItem(row)
        if self.results.currentItem() is None and self.results.topLevelItemCount():
            self.results.setCurrentItem(self.results.topLevelItem(0))
        self.describe()

    def describe(self):
        row = self.results.currentItem()
        spec = next((s for s in self.desktop.action_catalog if row and s.id == row.data(0, Qt.ItemDataRole.UserRole)), None)
        state = action_state(spec, self.desktop.session) if spec else None
        self.details.setText(spec.help if spec else 'No matching actions.')
        self.message.setText(state.reason if state else '')
        self.run_button.setEnabled(bool(state and state.enabled))

    def invoke_selected(self):
        row = self.results.currentItem()
        if row is None:
            return False
        identity = row.data(0, Qt.ItemDataRole.UserRole)
        spec = next(s for s in self.desktop.action_catalog if s.id == identity)
        state = action_state(spec, self.desktop.session)
        if not state.enabled:
            self.message.setText(state.reason)
            return False
        self.action_id = identity
        self.accept()
        return True
