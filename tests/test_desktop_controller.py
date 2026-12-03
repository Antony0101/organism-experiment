import pytest

from simworld.editor import EditorSession, ValidationError
from simworld.editor.desktop import DesktopController


def test_controller_one_session_bounded_clock_and_complete_notifications(monkeypatch):
    session = EditorSession()
    controller = DesktopController(session)
    calls = []
    monkeypatch.setattr(session, "advance", lambda seconds: calls.append(seconds))
    controller.advance(50)
    assert calls == [.25] and controller.session is session
    seen = []
    controller.subscribe(lambda topics: seen.append((topics, len(session.history))))
    def edit():
        with session.transaction("two entities"):
            session.create_entity()
            session.create_entity()
    controller.perform(edit)
    assert len(seen) == 1 and seen[0][1] == 1
    controller.close()
    assert not session._listeners


def test_refresh_cannot_reenter_model():
    controller = DesktopController()
    def subscriber(topics):
        with pytest.raises(ValidationError):
            controller.perform(controller.session.create_entity)
    controller.subscribe(subscriber)
    controller.perform(controller.session.create_entity)
    assert len(controller.session.world.entities()) == 1


def test_epoch_revision_restore_and_rolled_back_transaction():
    controller = DesktopController()
    session = controller.session
    controller.perform(session.create_entity)
    assert controller.epoch == 0 and controller.revision == 1
    count = controller.publications
    def failed():
        with session.transaction("rollback"):
            session.create_entity()
            raise ValueError("fail")
    with pytest.raises(ValueError):
        controller.perform(failed)
    assert len(session.world.entities()) == 1 and controller.publications == count+1
    controller.perform(session.play)
    controller.perform(session.stop)
    assert controller.epoch == 1
    controller.perform(session.new_scene, 5, 6)
    assert controller.epoch == 2


def test_view_failure_is_diagnostic_after_successful_model_edit():
    controller = DesktopController()
    controller.subscribe(lambda topics: (_ for _ in ()).throw(RuntimeError("broken view")))
    entity = controller.perform(controller.session.create_entity)
    assert controller.session.world.is_alive(entity) and len(controller.session.history) == 1
    assert "view refresh failed" in controller.session.log.entries()[-1].message
