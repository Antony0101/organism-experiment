import json
import pytest

from simworld import World, Position
from simworld.editor import EditorSession
from simworld.editor.desktop import DesktopController
from simworld.editor.recovery import AutosaveScheduler, RecoveryStore
from simworld.editor.commands import SetField
from simworld.editor.state import world_fingerprint, store_order


class Clock:
    now = 0
    def __call__(self):
        return self.now


@pytest.fixture
def setup(tmp_path):
    c = DesktopController(EditorSession(World(8, 8, seed=7)))
    clock = Clock()
    autosave = AutosaveScheduler(c, RecoveryStore(tmp_path / 'recovery'), clock=clock)
    yield c, clock, autosave
    autosave.close()
    c.close()


def test_debounce_and_manual_files_history_dirty_are_unchanged(setup, tmp_path):
    c, clock, a = setup
    s = c.session
    c.perform(s.create_entity)
    assert a.deadline == 2 and not a.poll()
    clock.now = 1
    c.perform(s.create_entity)
    assert a.deadline == 3
    before = (world_fingerprint(s.world), store_order(s.world), s.history.token, s.dirty, s.scene_path,
              tuple(s.recent.paths), s.history._sealed)
    clock.now = 3
    assert a.poll() and a.last_bundle.is_dir()
    assert before == (world_fingerprint(s.world), store_order(s.world), s.history.token, s.dirty, s.scene_path,
                      tuple(s.recent.paths), s.history._sealed)
    assert a.deadline is None and not a.poll()
    e = s.world.entities()[0]
    c.perform(s.set_field, e, Position, 'x', 2)
    path = c.perform(s.save_scene, tmp_path / 'manual.scene.json')
    payload = path.read_bytes()
    clock.now = 99
    assert not a.poll() and path.read_bytes() == payload and not s.dirty


def test_preview_and_paused_never_write_and_stop_resumes_authored_pending(setup):
    c, clock, a = setup
    s = c.session
    e = c.perform(s.create_entity, position=(1, 1))
    authored = world_fingerprint(s.world)
    c.perform(s.play)
    s.world.get(e, Position).x = 7
    c.advance(.1)
    clock.now = 100
    assert not a.poll() and a.last_bundle is None
    c.perform(s.pause)
    assert not a.poll()
    c.perform(s.stop)
    assert a.poll() and world_fingerprint(s.world) == authored
    scene = json.loads(a.store.current(s.document_id).members['scene.scene.json'])
    assert scene['world']['tick'] == 0
    assert scene['world']['components']['Position'][0][1]['x'] == 1
    # Preview/Stop itself never starts another capture.
    c.perform(s.play)
    c.advance(.1)
    c.perform(s.stop)
    assert not a.poll()


def test_transactions_gestures_and_modal_work_defer_without_dropping_pending(setup):
    c, clock, a = setup
    s = c.session
    e = c.perform(s.create_entity)
    clock.now = 10
    s._pointer_active = True
    assert not a.poll() and a.deadline is not None
    s.pointer_up()  # No notification, pending must survive.
    a.blocked = lambda: True
    assert not a.poll()
    a.blocked = lambda: False
    with s.transaction('held transaction'):
        s.set_field(e, Position, 'x', 3)
        assert not a.poll()
    clock.now = 20
    assert a.poll()


def test_failed_transaction_does_not_schedule_and_undo_redo_do(setup):
    c, clock, a = setup
    s = c.session
    def failed():
        with s.transaction('rollback'):
            s.create_entity()
            raise ValueError('rollback')
    with pytest.raises(ValueError):
        c.perform(failed)
    assert a.deadline is None and not s.dirty
    c.perform(s.create_entity)
    clock.now = 5
    assert a.poll()
    c.perform(s.create_entity)
    c.perform(s.undo)
    assert a.deadline is not None
    c.perform(s.redo)
    clock.now = 10
    assert a.poll()


def test_failure_backoff_new_document_identity_and_successful_retry(setup, monkeypatch):
    c, clock, a = setup
    s = c.session
    c.perform(s.create_entity)
    real_write = a.store.write
    def fail(capture):
        raise OSError('disk full')
    monkeypatch.setattr(a.store, 'write', fail)
    clock.now = 2
    token = s.history.token
    assert not a.poll() and a.last_error == 'disk full' and a.deadline == 17
    assert s.history.token == token and s.dirty
    clock.now = 3
    c.perform(s.create_entity)
    assert a.deadline == 17  # New edits do not defeat failure backoff.
    monkeypatch.setattr(a.store, 'write', real_write)
    clock.now = 17
    assert a.poll() and not a.last_error
    original = s.document_id
    c.perform(s.new_scene, 2, 2)
    assert s.document_id != original and a.deadline is None and a.last_bundle is None


def test_selection_noops_and_failed_reload_do_not_schedule(setup):
    c, clock, a = setup
    s = c.session
    e = c.perform(s.create_entity)
    clock.now = 3
    assert a.poll()
    c.perform(s.clear_selection)
    c.perform(s.set_field, e, Position, 'x', s.world.get(e, Position).x)
    c.perform(s.reload_plugin, 'missing')
    assert a.deadline is None


def test_successful_reload_schedules_even_with_same_dirty_history_token(setup, tmp_path):
    c, clock, a = setup
    s = c.session
    plugin = tmp_path / 'autosave_probe.py'
    plugin.write_text('from simworld import system\n@system\ndef autosave_probe(world): pass\n')
    s.world.load_plugins(tmp_path)
    c.perform(s.create_entity)
    clock.now = 3
    assert a.poll()
    token = s.history.token
    c.perform(s.reload_plugin, 'autosave_probe')
    assert s.history.token == token and a.deadline == 5
    clock.now = 5
    assert a.poll()
