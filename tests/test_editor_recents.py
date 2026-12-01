import json
from pathlib import Path

import pytest


def test_recent_paths_are_unique_absolute_newest_first_bounded_and_persistent(tmp_path):
    from simworld.editor.scenes import RecentFiles
    path = tmp_path / "config" / "recent.json"
    files = [tmp_path / f"{n}.scene.json" for n in range(3)]
    for p in files:
        p.touch()
    recent = RecentFiles(path, limit=2)
    for p in files:
        recent.add(p)
    recent.add(files[1])
    assert recent.paths == [str(files[1]), str(files[2])]
    assert RecentFiles(path, limit=2).paths == recent.paths
    files[2].unlink()
    assert recent.existing() == [str(files[1])]
    recent.remove(files[1])
    assert recent.paths == [str(files[2])]


@pytest.mark.parametrize("text", ["not json", "{}", '[1, null, ""]'])
def test_bad_recent_files_are_tolerated(tmp_path, text):
    from simworld.editor.scenes import RecentFiles
    path = tmp_path / "recent.json"
    path.write_text(text)
    assert RecentFiles(path).paths == []


def test_recent_io_failures_do_not_break_in_memory_updates(tmp_path, monkeypatch):
    from simworld.editor.scenes import RecentFiles
    path = tmp_path / "directory"
    path.mkdir()
    recent = RecentFiles(path)
    recent.add(tmp_path / "scene.json")
    assert recent.paths == [str(tmp_path / "scene.json")]
    recent.remove(tmp_path / "scene.json")
    assert recent.paths == []
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "isolated"))
    assert RecentFiles.default_path() == tmp_path / "isolated" / "simworld-editor" / "recent.json"
    with pytest.raises(ValueError):
        RecentFiles(path, limit=0)


def test_recent_load_skips_symlink_loops_without_losing_good_entries(tmp_path):
    from simworld.editor.scenes import RecentFiles
    looping = tmp_path / "loop"
    looping.symlink_to(looping)
    good = tmp_path / "good.scene.json"
    good.touch()
    config = tmp_path / "recent.json"
    config.write_text(json.dumps([str(looping), str(good)]))
    assert RecentFiles(config).paths == [str(good)]
