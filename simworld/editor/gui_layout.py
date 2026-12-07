"""Scrollable native content without replacing controls or their drafts."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QFrame, QScrollArea


class ContentScrollArea(QScrollArea):
    """Reveal retained focus when font/layout changes produce new scroll ranges."""

    def __init__(self):
        super().__init__()
        self._focus_reveal_pending = False
        self.horizontalScrollBar().rangeChanged.connect(self.queue_focus_reveal)
        self.verticalScrollBar().rangeChanged.connect(self.queue_focus_reveal)

    def queue_focus_reveal(self, *args):
        if not self._focus_reveal_pending:
            self._focus_reveal_pending = True
            QTimer.singleShot(0, self, self.reveal_focus)

    def reveal_focus(self):
        self._focus_reveal_pending = False
        focused = QApplication.focusWidget()
        if (focused is not None and self.isVisible() and self.widget() is not None
                and self.widget().isAncestorOf(focused)):
            reveal_in_scroll_areas(focused)


def scroll_content(widget, *, name):
    """Keep an existing content tree reachable at large fonts/small screens."""
    area = ContentScrollArea()
    area.setObjectName(name)
    area.setAccessibleName(name.replace('_', ' '))
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidget(widget)
    return area


def reveal_in_scroll_areas(widget):
    """Reveal an existing focus target after layout, without changing focus."""
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QScrollArea) and parent.widget() is not None:
            if parent.widget().isAncestorOf(widget):
                parent.ensureWidgetVisible(widget, 4, 4)
        parent = parent.parentWidget()
