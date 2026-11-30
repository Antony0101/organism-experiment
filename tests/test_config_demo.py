"""The config demo delegates setup to JSON and works outside the checkout."""
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from simworld import render_rgb, world_from_config
from tests.test_render import decode_test_png

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'examples/config_demo.py'


def test_default_config_demo_uses_the_shipped_recipe_from_any_working_directory(tmp_path):
    result = subprocess.run([sys.executable, str(SCRIPT), '--steps', '2'],
                            cwd=tmp_path, capture_output=True, text=True, check=True)
    world = world_from_config(ROOT / 'examples/config_world.json')
    initial = world.count()
    world.run(2)
    assert result.stderr == ''
    assert result.stdout.splitlines() == ['tick population', f'0 {initial}', f'2 {world.count()}']
    assert list(tmp_path.iterdir()) == []


def test_custom_recipe_controls_population_dimensions_and_saved_frame(tmp_path):
    recipe = {
        'width': 7, 'height': 3, 'seed': 4, 'modules': [],
        'prefabs': {'dot': {'Position': {}, 'Appearance': {'color': [12, 34, 56]}}},
        'spawn': [{'prefab': 'dot', 'count': 2, 'overrides': {'Position': {'x': 1.5, 'y': .5}}}],
    }
    source = tmp_path / 'custom.json'
    source.write_text(json.dumps(recipe), encoding='utf-8')
    before = source.read_bytes()
    frame = tmp_path / 'nested' / 'final.png'
    result = subprocess.run([sys.executable, str(SCRIPT), str(source), '--steps', '3', '--out', str(frame)],
                            cwd=tmp_path, capture_output=True, text=True, check=True)
    assert result.stdout.splitlines() == ['tick population', '0 2', '3 2']
    world = world_from_config(source)
    world.run(3)
    pixels = decode_test_png(frame.read_bytes())
    assert pixels.shape == (3, 7, 3) and pixels[0, 1].tolist() == [12, 34, 56]
    np.testing.assert_array_equal(pixels, render_rgb(world))
    assert source.read_bytes() == before


def test_zero_step_config_demo_reports_initial_state_once(tmp_path):
    result = subprocess.run([sys.executable, str(SCRIPT), '--steps', '0'], cwd=tmp_path,
                            capture_output=True, text=True, check=True)
    assert result.stdout.splitlines() == ['tick population', '0 60']


def test_config_demo_rejects_negative_steps_before_opening_recipe(tmp_path):
    result = subprocess.run([sys.executable, str(SCRIPT), 'missing.json', '--steps', '-1'],
                            cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 2 and '--steps must be non-negative' in result.stderr
