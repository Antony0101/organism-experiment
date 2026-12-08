"""Native project destinations and persisted project settings."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
                              QLabel, QLineEdit, QPushButton, QFileDialog, QComboBox)

from .errors import ProjectError
from .gui_keyboard import mark_default_button
from .project_save import validate_destination


class ProjectDestinationDialog(QDialog):
    def __init__(self, desktop, *, new=False):
        super().__init__(desktop.main)
        self.desktop = desktop
        self.source = None if new else desktop.session.project
        self.setWindowTitle("New project" if new else "Save project as")
        self.resize(730, 340)
        layout = QVBoxLayout(self)
        text = ("Create a fresh world in a new project folder. Current work is reviewed before replacement."
                if new else "Save your current scene into a new project folder and continue editing there. "
                "An existing project's other scenes and saved plugin files are copied. Unsaved Python text is separate.")
        explanation = QLabel(text)
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        form = QFormLayout()
        self.name = QLineEdit(self.source.name + " copy" if self.source else "My Project")
        base = self.source.root.parent if self.source else Path.cwd()
        self.folder = QLineEdit(str(base / "my_project"))
        location = QHBoxLayout()
        location.addWidget(self.folder, 1)
        self.browse = QPushButton("Choose parent folder…")
        self.browse.clicked.connect(self.choose_parent)
        location.addWidget(self.browse)
        form.addRow("Project name", self.name)
        form.addRow("New project folder", location)
        layout.addLayout(form)
        self.message = QLabel("The destination folder must not already exist.")
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.message)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        self.save_button = QPushButton("Continue" if new else "Save project copy")
        mark_default_button(self.save_button)
        self.save_button.clicked.connect(self.accept)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.save_button)
        layout.addLayout(buttons)

    def choose_parent(self):
        parent = QFileDialog.getExistingDirectory(self, "Choose parent folder", str(Path(self.folder.text()).parent))
        if parent:
            self.folder.setText(str(Path(parent) / (Path(self.folder.text()).name or "my_project")))

    def specification(self):
        if not self.folder.text().strip():
            raise ProjectError("Choose a new project folder.")
        name = self.name.text().strip()
        if not name:
            raise ProjectError("Enter a nonempty project name.")
        return {"folder": validate_destination(self.folder.text().strip(), self.source), "name": name}

    def accept(self):
        try:
            self.specification()
        except (OSError, ValueError, ProjectError) as error:
            self.message.setText(str(error))
            return
        super().accept()


class ProjectSettingsDialog(QDialog):
    def __init__(self, desktop):
        super().__init__(desktop.main)
        self.desktop = desktop
        self.project = desktop.session.project
        self.document = desktop.session.document_id
        self.setWindowTitle("Project settings")
        self.resize(650, 290)
        layout = QVBoxLayout(self)
        description = QLabel("Set the project name and the scene opened at startup. Save settings writes project.json; scene edits use their existing Save commands.")
        description.setWordWrap(True)
        layout.addWidget(description)
        form = QFormLayout()
        self.name = QLineEdit(self.project.name)
        self.startup = QComboBox()
        for path in self.project.scenes():
            relative = path.relative_to(self.project.root).as_posix()
            self.startup.addItem(relative, relative)
        if not self.startup.count():
            self.startup.addItem('No saved scene yet', '')
        startup = self.project.main_scene_path()
        current = self.startup.findData(startup.relative_to(self.project.root).as_posix() if startup else '')
        self.startup.setCurrentIndex(current)
        form.addRow("Project name", self.name)
        form.addRow("Startup scene", self.startup)
        layout.addLayout(form)
        self.message = QLabel(str(self.project.root))
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.message)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        self.save_button = QPushButton("Save settings")
        mark_default_button(self.save_button)
        self.save_button.clicked.connect(self.save)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.save_button)
        layout.addLayout(buttons)

    def save(self):
        def update():
            session = self.desktop.session
            if session.project is not self.project or session.document_id != self.document:
                raise ProjectError("The project changed. Reopen Project settings.")
            if self.startup.currentIndex() < 0:
                raise ProjectError("Choose an existing startup scene.")
            return session.update_project_settings(name=self.name.text(), main_scene=self.startup.currentData())
        self.desktop.call(update)
        if self.desktop.last_error:
            self.message.setText(self.desktop.last_error)
            return False
        self.accept()
        return True
