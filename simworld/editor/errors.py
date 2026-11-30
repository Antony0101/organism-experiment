"""Errors shared by editor models, commands and future front ends."""

from ..errors import SimWorldError

__all__ = ["EditorError", "ValidationError", "EditorModeError", "SceneError",
           "ProjectError", "SchemaError"]


class EditorError(SimWorldError):
    """Base exception for editor operations."""


class ValidationError(EditorError):
    """An edit contains an invalid value."""


class EditorModeError(EditorError):
    """An operation is unavailable in the current editor mode."""


class SceneError(EditorError):
    """A scene cannot be read or written."""


class ProjectError(EditorError):
    """A project cannot be read or written."""


class SchemaError(EditorError):
    """A user component schema is invalid."""
