"""Event payloads, handler registration and bounded FIFO dispatch."""

from __future__ import annotations

import dataclasses as dc
import typing as t
from collections import deque
from operator import index

from .registry import active_world

if t.TYPE_CHECKING:
    from .world import World


__all__ = ["Event", "HandlerDef", "on", "EventBus"]


class Event:
    """A named event whose payload fields can be read as attributes."""

    def __init__(self, name: str, data: dict[str, t.Any]):
        self.name = name
        self.data = data

    def __getattr__(self, field):
        try:
            return self.data[field]
        except KeyError:
            available = ", ".join(sorted(self.data)) or "(none)"
            raise AttributeError(
                f"Event {self.name!r} has no field {field!r}. Available fields: {available}."
            ) from None

    def __repr__(self):
        return f"Event({self.name!r}, {self.data!r})"


@dc.dataclass
class HandlerDef:
    """An event handler and its ordering and module metadata."""

    event: str
    fn: t.Callable[[World, Event], None]
    name: str = ""
    order: float = 0
    module: str | None = None
    seq: int = 0


def on(event, *, order=0, name=None):
    """Attach handler metadata and register inside an active loading context."""
    def decorate(fn):
        definition = HandlerDef(
            event=event, fn=fn, name=fn.__name__ if name is None else name, order=order,
        )
        fn.__sim_handlers__ = [*getattr(fn, "__sim_handlers__", ()), definition]
        world = active_world()
        if world is not None:
            world.events.add_handler(definition)
        return fn

    return decorate


class EventBus:
    """Own a world's queued events and ordered handler registrations."""

    def __init__(self, world: World):
        self._world = world
        self.queue: deque[Event] = deque()
        self.handlers: dict[str, list[HandlerDef]] = {}
        self.dispatched = 0
        self._seq = 0

    def add_handler(self, hd: HandlerDef) -> None:
        """Store a world-owned copy, ordered by priority and registration sequence."""
        registered = dc.replace(hd, seq=self._seq)
        module = self._world._current_module
        if module is not None:
            registered.module = module
        handlers = self.handlers.setdefault(registered.event, [])
        handlers.append(registered)
        handlers.sort(key=lambda definition: (definition.order, definition.seq))
        self._seq += 1

    def has_handlers(self, name: str) -> bool:
        """Report whether a specific or wildcard registration matches the name."""
        return bool(self.handlers.get(name) or self.handlers.get("*"))

    def emit(self, name: str, **data) -> None:
        """Queue an event without invoking handlers, even if no handler matches."""
        self.queue.append(Event(name, data))

    def dispatch(self, max_events=100_000) -> int:
        """Drain queued events, including handler emissions, within an event budget."""
        max_events = index(max_events)
        if max_events < 0:
            raise ValueError("max_events must be non-negative.")
        processed = 0
        while self.queue:
            if processed >= max_events:
                raise RuntimeError(
                    f"Event dispatch reached {max_events} events with more pending; "
                    "possible endless re-emit."
                )
            event = self.queue.popleft()
            specific = self.handlers.get(event.name, ())
            wildcard = self.handlers.get("*", ()) if event.name != "*" else ()
            # Snapshot both groups before callbacks can change their membership.
            handlers = (*specific, *wildcard)
            for hd in handlers:
                module_enabled = getattr(self._world, "module_enabled", None)
                if hd.module is not None and module_enabled is not None and not module_enabled(hd.module):
                    continue
                hd.fn(self._world, event)
            processed += 1
            self.dispatched += 1
        return processed
