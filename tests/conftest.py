"""Shared fixtures for isolated simworld tests."""

import pytest


@pytest.fixture
def clean_components():
    """Restore component registrations after each requesting test."""
    try:
        from simworld.registry import COMPONENTS
    except ModuleNotFoundError as exc:
        if exc.name != "simworld.registry":
            raise
        # The scaffold has no registry yet; activate cleanup once it exists.
        yield
        return

    before = dict(COMPONENTS.items())
    try:
        yield
    finally:
        for name in COMPONENTS.names():
            if name not in before:
                COMPONENTS.unregister(name)
        for name, info in before.items():
            COMPONENTS.register(name, info, replace=True)


@pytest.fixture
def world():
    """The complete built-in world from BLUEPRINT.md §9.2."""
    from simworld import BUILTIN_MODULES, World

    instance = World(20, 20, seed=1, modules=BUILTIN_MODULES)
    instance.define_terrain("land", 0, 1.0, True, (90, 140, 70), fertility=1.0)
    instance.define_terrain("mud", 1, 2.0, True, (120, 90, 55), fertility=1.5)
    instance.define_terrain("water", 2, 4.0, True, (40, 90, 200), fertility=0.0)
    instance.define_terrain("rock", 3, 1.0, False, (100, 100, 100))
    instance.fill_terrain("land")
    return instance
