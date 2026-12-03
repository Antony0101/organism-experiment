import json
from uuid import uuid4
from simworld import World
from simworld.editor import EditorSession
from simworld.editor.recovery import RecoveryStore, capture_recovery


def test_catalog_distinguishes_untitled_projects_corruption_and_partial(tmp_path):
    store = RecoveryStore(tmp_path)
    sessions = [EditorSession(World(2, 2)), EditorSession(World(2, 2))]
    for s in sessions:
        s.world.resources['opaque'] = object()
        store.write(capture_recovery(s))
    partial = uuid4().hex
    (tmp_path / partial / 'bundles' / '.incomplete.tmp').mkdir(parents=True)
    invalid = uuid4().hex
    (tmp_path / invalid).mkdir()
    (tmp_path / invalid / 'current.json').write_text('null')
    entries = store.discover()
    valid = [e for e in entries if e.status == 'valid']
    assert {e.document_id for e in valid} == {s.document_id for s in sessions}
    assert all(e.scene_name == 'untitled' and e.source_path is None for e in valid)
    assert all(any('opaque' in d for d in e.diagnostics) for e in valid)
    assert {e.document_id: e.status for e in entries}[partial] == 'incomplete'
    assert {e.document_id: e.status for e in entries}[invalid] == 'invalid'
    assert (tmp_path / invalid / 'current.json').read_text() == 'null'


def test_catalog_ignores_foreign_names_and_does_not_follow_symlinks(tmp_path):
    store = RecoveryStore(tmp_path / 'recovery')
    assert store.discover() == []
    store.root.mkdir()
    (store.root / 'foreign-data').mkdir()
    outside = tmp_path / 'outside'
    outside.mkdir()
    (store.root / uuid4().hex).symlink_to(outside, target_is_directory=True)
    entries = store.discover()
    assert len(entries) == 1 and entries[0].status == 'invalid'
    assert list(outside.iterdir()) == []
