"""Native welcome choices; every replacement uses the shared document policy."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QGridLayout, QHBoxLayout,
                              QLabel, QPushButton, QTreeWidget, QTreeWidgetItem,
                              QHeaderView, QFormLayout, QSpinBox, QLineEdit,
                              QComboBox)

from .errors import ValidationError


class NewWorldDialog(QDialog):
    """Collect a world specification without allocating or publishing a world."""

    def __init__(self, parent=None, *, width=64, height=64, seed=0):
        super().__init__(parent)
        self.setWindowTitle("Create a world")
        self.resize(520, 360)
        layout = QVBoxLayout(self)
        explanation = QLabel("Choose the size, random seed and starting contents of your world. Create applies these choices after you review your current work.")
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        form = QFormLayout()
        self.width = QSpinBox()
        self.height = QSpinBox()
        for control, value in ((self.width, width), (self.height, height)):
            control.setRange(1, 1024)
            control.setValue(value)
            control.setSuffix(" cells")
        self.seed = QLineEdit(str(seed))
        self.seed.setToolTip("A non-negative whole number. The same seed and choices produce the same starting world.")
        self.template = QComboBox()
        self.template.addItem("Empty world", "empty")
        self.template.addItem("Moving agents", "agents")
        form.addRow("Width", self.width)
        form.addRow("Height", self.height)
        form.addRow("Seed", self.seed)
        form.addRow("Starting template", self.template)
        layout.addLayout(form)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.create_button = QPushButton("Create")
        self.cancel_button = QPushButton("Cancel")
        buttons.addWidget(self.create_button)
        buttons.addWidget(self.cancel_button)
        layout.addLayout(buttons)
        self.create_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        self.width.valueChanged.connect(self.update_summary)
        self.height.valueChanged.connect(self.update_summary)
        self.seed.textChanged.connect(self.update_summary)
        self.template.currentIndexChanged.connect(self.update_summary)
        self.update_summary()

    def specification(self):
        text = self.seed.text().strip()
        if not text or not text.isascii() or not text.isdecimal():
            raise ValidationError("Seed must be a non-negative whole number, such as 0 or 42.")
        try:
            seed = int(text)
        except ValueError as error:
            raise ValidationError("Seed is too long to read. Enter a shorter whole number.") from error
        template = self.template.currentData()
        if template not in ("empty", "agents"):
            raise ValidationError("Choose an empty world or moving agents template.")
        return {"width": self.width.value(), "height": self.height.value(),
                "seed": seed, "example": template == "agents"}

    def update_summary(self, *unused):
        width, height = self.width.value(), self.height.value()
        agents = min(12, width * height) if self.template.currentData() == "agents" else 0
        size = f"{width} × {height} cells ({width * height:,} total)"
        try:
            specification = self.specification()
        except ValidationError as error:
            self.summary.setText(f"{size}\nTemplate: {self.template.currentText()}\nAgents: {agents}\nSeed: enter a valid whole number")
            self.message.setText(str(error))
        else:
            self.summary.setText(f"{size}\nSeed: {specification['seed']}\nTemplate: {self.template.currentText()}\nAgents: {agents}")
            self.message.clear()

    def accept(self):
        try:
            self.specification()
        except ValidationError as error:
            self.message.setText(str(error))
            return
        super().accept()


class WelcomeDialog(QDialog):
    """Choose a workspace without changing the current scene until accepted."""

    def __init__(self, desktop):
        super().__init__(desktop.main)
        self.desktop = desktop
        self.setWindowTitle("Welcome to Simworld")
        self.resize(960, 600)
        layout = QVBoxLayout(self)
        introduction = QLabel("Choose how to begin. Your current work stays open until you complete a replacement workflow.")
        introduction.setWordWrap(True)
        layout.addWidget(introduction)

        choices = QGridLayout()
        self.create_button = QPushButton("Create world")
        self.project_button = QPushButton("New project…")
        self.open_button = QPushButton("Open project…")
        self.example_button = QPushButton("Try example")
        for index, (button, explanation, operation) in enumerate((
            (self.create_button, "Start a new world for your own simulation.", "new_world"),
            (self.project_button, "Create and save a fresh world in its own project folder.", "new_project"),
            (self.open_button, "Open a folder containing a Simworld project and its scenes.", "open_project"),
            (self.example_button, "Explore an example world and try the editor controls.", "example"),
        )):
            description = QLabel(explanation)
            description.setWordWrap(True)
            choices.addWidget(button, index, 0)
            choices.addWidget(description, index, 1)
            button.clicked.connect(lambda checked=False, op=operation: self.run(op))
        choices.setColumnStretch(1, 1)
        layout.addLayout(choices)

        layout.addWidget(QLabel("Recent projects — continue work in a project you opened before."))
        self.recent_tree = QTreeWidget()
        self.recent_tree.setHeaderLabels(["Project folder", "Location", "Availability"])
        header = self.recent_tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.recent_tree.currentItemChanged.connect(self.selected)
        self.recent_tree.itemDoubleClicked.connect(lambda item, column: self.open_recent())
        layout.addWidget(self.recent_tree, 1)

        recent_actions = QHBoxLayout()
        self.open_recent_button = QPushButton("Open selected")
        self.locate_button = QPushButton("Locate project folder…")
        self.remove_button = QPushButton("Remove from recent")
        recent_actions.addWidget(self.open_recent_button)
        recent_actions.addWidget(self.locate_button)
        recent_actions.addWidget(self.remove_button)
        recent_actions.addStretch(1)
        layout.addLayout(recent_actions)
        self.open_recent_button.clicked.connect(self.open_recent)
        self.locate_button.clicked.connect(self.locate_recent)
        self.remove_button.clicked.connect(self.remove_recent)

        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.keep_button = QPushButton("Keep working")
        self.keep_button.clicked.connect(self.reject)
        layout.addWidget(self.keep_button)
        self.refresh()

    def selected_path(self):
        row = self.recent_tree.currentItem()
        return row.data(0, Qt.ItemDataRole.UserRole) if row else None

    @staticmethod
    def available(path):
        return path is not None and (Path(path) / "project.json").is_file()

    def refresh(self):
        selected = self.selected_path()
        self.recent_tree.clear()
        restored = None
        for path in self.desktop.recent_projects.paths:
            folder = Path(path)
            available = self.available(path)
            row = QTreeWidgetItem([folder.name, str(folder), "Available" if available else "Missing project.json"])
            row.setData(0, Qt.ItemDataRole.UserRole, str(folder))
            row.setToolTip(1, str(folder))
            self.recent_tree.addTopLevelItem(row)
            if str(folder) == selected:
                restored = row
        if self.recent_tree.topLevelItemCount():
            self.recent_tree.setCurrentItem(restored or self.recent_tree.topLevelItem(0))
        else:
            self.selected(None)

    def selected(self, current, previous=None):
        path = self.selected_path()
        available = self.available(path)
        self.open_recent_button.setEnabled(available)
        self.locate_button.setEnabled(path is not None and not available)
        self.remove_button.setEnabled(path is not None)
        if path is None:
            self.message.setText("No recent projects yet. Create a world, open a project, or try the example above.")
        elif available:
            self.message.setText("Open this project's main scene. You can review any unsaved work before replacing it.")
        else:
            self.message.setText("This project is missing or its folder has moved. Locate its new folder, or remove this recent entry.")

    def run(self, operation, path=None):
        try:
            accepted = self.desktop.document_action(operation, path, _from_welcome=True)
        except Exception as error:
            self.message.setText(f"Cannot continue: {error}")
            return False
        if accepted:
            self.accept()
        else:
            self.message.setText(self.desktop.last_error or "Action canceled; your current work is still open.")
        return bool(accepted)

    def open_recent(self):
        path = self.selected_path()
        if not self.available(path):
            self.selected(self.recent_tree.currentItem())
            return False
        return self.run("open_project", path)

    def locate_recent(self):
        old = self.selected_path()
        if old is None:
            return False
        try:
            chosen = self.desktop.choose_project()
            if not chosen:
                self.message.setText("Locate canceled; the recent project entry was kept.")
                return False
            folder = Path(chosen).expanduser().resolve()
            if not self.available(folder):
                self.message.setText("The selected folder has no project.json. Choose the Simworld project folder.")
                return False
            if not self.run("open_project", str(folder)):
                return False
            if folder != Path(old):
                self.desktop.recent_projects.remove(old)
            return True
        except Exception as error:
            self.message.setText(f"Cannot locate project: {error}")
            return False

    def remove_recent(self):
        path = self.selected_path()
        if path is None:
            return
        self.desktop.recent_projects.remove(path)
        self.refresh()
        self.message.setText("Removed the recent entry. Project files and your current work were kept.")
