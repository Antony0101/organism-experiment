"""Searchable reference targets; full IDs never pass through a numeric widget."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QTreeWidget, QTreeWidgetItem, QPushButton

from .reference_tools import describe_reference, reference_candidates


class EntityReferenceDialog(QDialog):
    def __init__(self, desktop, current, exclude=None, parent=None):
        super().__init__(parent or desktop.main)
        self.desktop, self.exclude = desktop, exclude
        self.selected_id = current if type(current) is int else None
        self.setWindowTitle('Choose entity reference')
        self.resize(650, 460)
        layout = QVBoxLayout(self)
        self.current = QLabel('Current: ' + describe_reference(desktop.session.world, current).label)
        self.current.setTextFormat(Qt.TextFormat.PlainText)
        self.current.setWordWrap(True)
        layout.addWidget(self.current)
        self.search = QLineEdit()
        self.search.setObjectName('reference_search')
        self.search.setPlaceholderText('Search entity name or full ID')
        layout.addWidget(self.search)
        self.targets = QTreeWidget()
        self.targets.setHeaderLabels(['Target', 'Full ID'])
        layout.addWidget(self.targets, 1)
        self.note = QLabel()
        layout.addWidget(self.note)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        self.cancel_button, self.apply_button = QPushButton('Cancel'), QPushButton('Use target')
        self.cancel_button.clicked.connect(self.reject)
        self.apply_button.clicked.connect(self.accept_target)
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.apply_button)
        layout.addLayout(buttons)
        self.search.textChanged.connect(self.refresh_targets)
        self.targets.itemSelectionChanged.connect(self.update_button)
        self.targets.itemActivated.connect(lambda *args: self.accept_target())
        self.refresh_targets()

    def refresh_targets(self, *args):
        candidates = reference_candidates(self.desktop.session.world, self.search.text(), exclude=self.exclude)
        self.targets.clear()
        rows = [(0, '(none — clear reference)'), *candidates]
        for entity, label in rows[:401]:
            item = QTreeWidgetItem([label, str(entity)])
            item.setData(0, Qt.ItemDataRole.UserRole, str(entity))
            self.targets.addTopLevelItem(item)
            if entity == self.selected_id:
                self.targets.setCurrentItem(item)
        self.note.setText(f'{len(candidates)} live matches; showing at most 400. Narrow the search to find a target.')
        self.update_button()

    def update_button(self):
        self.apply_button.setEnabled(self.targets.currentItem() is not None and self.desktop.session.mode == 'edit')

    def accept_target(self):
        item = self.targets.currentItem()
        if item is None or self.desktop.session.mode != 'edit':
            return
        target = int(item.data(0, Qt.ItemDataRole.UserRole))
        if target and not self.desktop.session.world.is_alive(target):
            self.error.setText('This target is no longer alive. Search for a live replacement or choose none.')
            return
        self.selected_id = target
        self.accept()
