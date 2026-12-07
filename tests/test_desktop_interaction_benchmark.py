"""Benchmark controls, evidence and inspection invariants, without native UI duplication."""
import json
from pathlib import Path
import tarfile

import pytest

from tools import desktop_interaction_benchmark as benchmark


def test_defaults_keep_fresh_repeats_and_raw_sample_counts_explicit():
    args = benchmark.parse_args(["--output", "/tmp/unused-scale-baseline"])
    assert args.populations == [1000, 3000, 10000]
    assert args.configs == ["main_only", "entities_only", "all_five"]
    assert (args.warmup, args.samples, args.repeats, args.seed) == (3, 10, 3, 88)
    assert len(args.populations) * len(args.configs) * args.repeats == 27


def test_one_entities_window_includes_mandatory_hidden_simulation():
    assert benchmark.CONFIGS["main_only"] == {"visible": ("Simulation",), "constructed": ("Simulation",)}
    assert benchmark.CONFIGS["entities_only"] == {
        "visible": ("Entities",), "constructed": ("Simulation", "Entities")}
    assert len(benchmark.CONFIGS["all_five"]["visible"]) == 5


def test_statistics_use_raw_nearest_rank_and_do_not_average_worker_percentiles():
    first, second, third = list(range(10)), list(range(10, 20)), list(range(20, 30))
    pooled = benchmark.summarize(first + second + third)
    assert pooled == {"n": 30, "median": 14.5, "p95": 28, "min": 0, "max": 29}
    assert pooled["p95"] != sum(benchmark.summarize(raw)["p95"] for raw in (first, second, third)) / 3
    with pytest.raises(ValueError):
        benchmark.summarize([])


@pytest.mark.parametrize("options", [
    ["--populations", "1"], ["--populations", "1000", "1000"],
    ["--configs", "main_only", "main_only"], ["--samples", "0"],
    ["--repeats", "0"], ["--warmup", "-1"], ["--seed", "-1"], ["--worker"],
])
def test_invalid_controls_reject_before_importing_qt_or_building_world(options):
    with pytest.raises(SystemExit) as caught:
        benchmark.parse_args(["--output", "/tmp/unused-scale-baseline", *options])
    assert caught.value.code == 2


def test_fixture_has_exact_population_hierarchy_and_full_generation_ids():
    first, entities = benchmark.build_fixture(53, 88)
    second, repeated = benchmark.build_fixture(53, 88)
    assert first.count() == 53 and entities == repeated
    assert entities[0] > 2**32 and entities[-1] > 2**32
    assert first.get(entities[19], "Parent").entity == entities[0]
    assert not first.has(entities[20], "Parent")
    assert first.get(entities[52], "Parent").entity == entities[40]
    from simworld.editor import world_fingerprint
    assert world_fingerprint(first) == world_fingerprint(second)


def test_inspection_oracle_allows_selection_and_camera_but_detects_rng_history_data():
    from simworld.editor import EditorSession
    world, entities = benchmark.build_fixture(3, 88)
    session = EditorSession(world)
    before = benchmark.inspection_snapshot(session)
    session.select(entities[-1])
    session.viewport.camera.pan(4, 5)
    benchmark.assert_inspection_unchanged(session, before)
    world.rng.random()
    with pytest.raises(AssertionError, match="rng"):
        benchmark.assert_inspection_unchanged(session, before)
    before = benchmark.inspection_snapshot(session)
    session.rename_entity(entities[0], "changed")
    with pytest.raises(AssertionError, match="fingerprint.*history.*dirty"):
        benchmark.assert_inspection_unchanged(session, before)


def make_source(root):
    for name, text in {"simworld/runtime.py": "print('runtime')\n", "tools/probe.py": "pass\n",
                       "benchmarks/bench.py": "pass\n", "pyproject.toml": "[project]\n"}.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def test_source_archive_is_allowlisted_and_parent_guard_detects_new_or_changed_code(tmp_path, monkeypatch):
    make_source(tmp_path)
    for name in (".aws/credentials", ".git/config", ".venv/key.py", "out/recovery/source.py", "tools/.secret.py"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("DO NOT ARCHIVE")
    output = tmp_path / "out/baseline"
    output.mkdir(parents=True)
    monkeypatch.setattr(benchmark, "ROOT", tmp_path)
    monkeypatch.setattr(benchmark, "HELPERS", ())
    # source_files' default is bound at definition; supply the temporary root.
    original_files, original_validate = benchmark.source_files, benchmark.validate_source
    monkeypatch.setattr(benchmark, "source_files", lambda root=tmp_path: original_files(root))
    monkeypatch.setattr(benchmark, "validate_source", lambda manifest: original_validate(manifest, tmp_path))
    source = benchmark.capture_source(output, True)
    assert source["archive_sha256"] == benchmark.digest(output / "source.tar.gz")
    with tarfile.open(output / "source.tar.gz") as archive:
        names = archive.getnames()
        assert set(names) == {"source/" + name for name in source["files"]} | {"source_manifest.json"}
        assert b"DO NOT ARCHIVE" not in b"".join(archive.extractfile(name).read() for name in names)
    assert json.loads((output / "source_manifest.json").read_text())["files"] == source["files"]
    benchmark.validate_source(source)
    (tmp_path / "simworld/runtime.py").write_text("changed\n")
    with pytest.raises(RuntimeError, match="runtime.py"):
        benchmark.validate_source(source)
    (tmp_path / "simworld/runtime.py").write_text("print('runtime')\n")
    (tmp_path / "simworld/new.py").write_text("pass\n")
    with pytest.raises(RuntimeError, match="new.py"):
        benchmark.validate_source(source)


def test_source_archive_refuses_symlink_file(tmp_path):
    make_source(tmp_path)
    external = tmp_path / "secret"
    external.write_text("private")
    (tmp_path / "simworld/alias.py").symlink_to(external)
    with pytest.raises(RuntimeError, match="symlink"):
        benchmark.source_files(tmp_path)


def test_parent_refuses_to_overwrite_existing_evidence(tmp_path):
    (tmp_path / "result.json").write_text("old evidence")
    args = benchmark.parse_args(["--output", str(tmp_path)])
    with pytest.raises(RuntimeError, match="empty output"):
        benchmark.run_parent(args)
    assert (tmp_path / "result.json").read_text() == "old evidence"


def test_exact_item_lookup_keeps_context_rows_and_full_generations():
    class Item:
        def __init__(self, entity, *children):
            self.entity, self.children = entity, children
        def data(self, column, role):
            assert column == 0 and role == "user"
            return str(self.entity)
        def childCount(self):
            return len(self.children)
        def child(self, index):
            return self.children[index]
    target = Item(2**61 + 71)
    context = Item(2**61 + 70, target)
    class Tree:
        def topLevelItemCount(self):
            return 1
        def topLevelItem(self, index):
            assert index == 0
            return context
    assert list(benchmark.tree_items(Tree())) == [context, target]
    assert benchmark.exact_entity_items(Tree(), 2**61 + 71, "user") == [target]
    assert benchmark.exact_entity_items(Tree(), 71, "user") == []
