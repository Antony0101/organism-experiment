"""The shipped toxin plugin exposes its model and reports real survivor counts."""
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from simworld import COMPONENTS, Energy, Metabolism, Position, World

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'examples/plugin_toxin'


def test_plugin_demo_builds_the_specified_patch_and_victim_population(clean_components):
    from examples.plugin_demo import build_world

    world = build_world(seed=7)
    assert (world.width, world.height) == (30, 30)
    assert world.count() == world.count('Toxin') == 20
    assert world.plugin_names() == ['plugin:toxin']
    assert 'victim' in world.prefabs
    expected = np.zeros((30, 30))
    expected[10:20, 10:20] = 4
    np.testing.assert_array_equal(world.layers['toxin'].data, expected)
    layer = world.layers['toxin']
    assert (layer.max, layer.decay_rate, layer.diffusion_rate, layer.color) == (5, .02, .05, (190, 60, 220))
    assert world.scheduler.get('toxin_damage').module == 'plugin:toxin'
    assert world.scheduler.get('toxin_damage').order == 5
    assert COMPONENTS.get('Toxin').cls().damage_per_unit == 2


def test_toxin_damage_uses_local_dose_component_rate_and_dt(clean_components):
    world = World(3, 2)
    world.load_plugins(PLUGIN)
    toxin = COMPONENTS.get('Toxin').cls
    poisoned = world.spawn(Position(1.5, .5), Energy(20), toxin(damage_per_unit=3))
    safe = world.spawn(Position(.5, 1.5), Energy(20), toxin())
    unmarked = world.spawn(Position(1.5, .5), Energy(20))
    world.spawn(Position(1.5, .5), toxin())  # No Energy: excluded from the query.
    world.layers['toxin'].set(1, 0, 4)
    world.step(dt=.5)
    assert world.get(poisoned, Energy).value == 14
    assert world.get(safe, Energy).value == world.get(unmarked, Energy).value == 20


def test_poison_death_is_reported_on_the_next_metabolism_update(clean_components):
    world = World(2, 2, modules=('metabolism',))
    world.load_plugins(PLUGIN)
    toxin = COMPONENTS.get('Toxin').cls
    entity = world.spawn(Position(.5, .5), Energy(1), Metabolism(basal=0), toxin())
    world.layers['toxin'].set(0, 0, 4)
    deaths = []
    world.on('died')(lambda w, event: deaths.append(event.cause))
    world.step()
    assert world.is_alive(entity) and world.get(entity, Energy).value == -7
    world.step()
    assert not world.is_alive(entity) and deaths == ['starvation']


def test_plugin_demo_cli_runs_from_outside_checkout_and_reports_real_counts(tmp_path, clean_components):
    result = subprocess.run(
        [sys.executable, str(ROOT / 'examples/plugin_demo.py'), '--steps', '21', '--seed', '7'],
        cwd=tmp_path, capture_output=True, text=True, check=True,
    )
    assert result.stderr == ''
    lines = result.stdout.splitlines()
    assert lines[0].split() == ['tick', 'survivors']
    observed = [tuple(map(int, line.split())) for line in lines[1:]]
    assert [tick for tick, _ in observed] == [0, 10, 20, 21]
    from examples.plugin_demo import build_world

    world = build_world(seed=7)
    expected = [(0, world.count())]
    for _ in range(21):
        world.step()
        if world.tick % 10 == 0 or world.tick == 21:
            expected.append((world.tick, world.count()))
    assert observed == expected and observed[0][1] == 20
    assert all(0 <= count <= 20 for _, count in observed)


@pytest.mark.parametrize('args', [['--steps', '-1'], ['--seed', '-1']])
def test_plugin_demo_rejects_invalid_run_arguments(tmp_path, args):
    result = subprocess.run([sys.executable, str(ROOT / 'examples/plugin_demo.py'), *args],
                            cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 2 and 'must be non-negative' in result.stderr
