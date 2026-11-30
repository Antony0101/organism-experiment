"""Benchmark scenarios rebuild seeded worlds and time only measured steps."""
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def bench():
    from benchmarks import bench
    return bench


def test_benchmark_defaults_match_the_blueprint(bench):
    args = bench.parse_args([])
    assert (args.size, args.entities, args.warmup, args.steps, args.repeats) == (200, 1000, 20, 200, 3)
    assert args.scenario == 'all' and not args.profile


@pytest.mark.parametrize('name', ['demo', 'walkers', 'fields'])
def test_benchmark_scenarios_have_the_documented_workload(bench, name):
    world = bench.build_scenario(name, size=12, entities=5, seed=7)
    assert (world.width, world.height) == (12, 12)
    assert world.count() == (0 if name == 'fields' else 5)
    kinds = {brain.kind for _, brain in world.query('Brain')}
    assert kinds == ({'random_walk'} if name == 'walkers' else {'seek_field'} if name == 'demo' else set())
    assert ('nutrients' in world.layers) is (name != 'walkers')
    world.step()
    assert world.tick == 1


def test_repeats_are_fresh_seeded_worlds_and_warmup_is_outside_timing(bench, monkeypatch):
    worlds, boundaries = [], []
    factory = bench.build_scenario
    def build(*args, **kwargs):
        world = factory(*args, **kwargs)
        worlds.append(world)
        return world
    def clock():
        boundaries.append((len(worlds), worlds[-1].tick))
        return perf_counter()
    monkeypatch.setattr(bench, 'build_scenario', build)
    monkeypatch.setattr(bench, 'perf_counter', clock)
    result = bench.measure('walkers', size=8, entities=3, seed=7, warmup=2, steps=3, repeats=2, profile=True)
    assert boundaries == [(1, 2), (1, 5), (2, 2), (2, 5)]
    assert len(worlds) == 2 and worlds[0] is not worlds[1]
    assert worlds[0].to_dict() == worlds[1].to_dict()
    manual = factory('walkers', size=8, entities=3, seed=7)
    manual.run(5)
    assert worlds[0].to_dict() == manual.to_dict()
    assert len(result['samples']) == 2
    assert all(sample['final_tick'] == 5 and sample['elapsed_seconds'] > 0 for sample in result['samples'])
    assert result['median_steps_per_second'] > 0
    assert 'brain_system' in result['profile_ms_per_step']
    assert all(value >= 0 for value in result['profile_ms_per_step'].values())


def test_benchmark_cli_reports_all_scenarios_machine_versions_and_profiles(tmp_path):
    result = subprocess.run([sys.executable, str(ROOT / 'benchmarks/bench.py'), '--size', '8',
                             '--entities', '3', '--warmup', '1', '--steps', '2', '--repeats', '2', '--profile'],
                            cwd=tmp_path, capture_output=True, text=True, check=True)
    assert result.stderr == ''
    assert 'Python:' in result.stdout and 'NumPy:' in result.stdout and 'Machine:' in result.stdout
    for name in ('demo', 'walkers', 'fields'):
        assert f'{name} median:' in result.stdout and f'{name} repeat 2:' in result.stdout
    assert 'ms/step' in result.stdout and 'brain_system' in result.stdout


@pytest.mark.parametrize('args', [['--steps', '0'], ['--repeats', '0'], ['--warmup', '-1'],
                                 ['--size', '0'], ['--entities', '-1'], ['--seed', '-1']])
def test_invalid_benchmark_controls_fail_before_building_worlds(bench, args):
    with pytest.raises(SystemExit) as caught:
        bench.parse_args(args)
    assert caught.value.code == 2
