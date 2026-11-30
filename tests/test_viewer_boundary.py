"""The optional viewer must not make graphics packages a core dependency."""
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_core_and_viewer_module_import_without_graphics_libraries():
    code = '''
import importlib.abc
import sys
class BlockGraphics(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'pygame', 'dearpygui'}:
            raise ModuleNotFoundError('graphics imports blocked', name=fullname)
sys.meta_path.insert(0, BlockGraphics())
import simworld
import examples.viewer_pygame
world = simworld.World(3, 2)
world.step()
assert world.tick == 1
assert not any(name.startswith(('pygame', 'dearpygui', 'simworld.editor')) for name in sys.modules)
'''
    result = subprocess.run([sys.executable, '-c', code], cwd=ROOT,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_viewer_help_does_not_require_optional_dependencies(tmp_path):
    result = subprocess.run([sys.executable, str(ROOT / 'examples/viewer_pygame.py'), '--help'],
                            cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0 and '--frames' in result.stdout
    assert 'Space' in result.stdout and 'Escape' in result.stdout


def test_missing_pygame_has_actionable_install_guidance(monkeypatch):
    import builtins
    from examples.viewer_pygame import main

    original = builtins.__import__
    def blocked(name, *args, **kwargs):
        if name == 'pygame':
            raise ModuleNotFoundError('pygame unavailable', name='pygame')
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', blocked)
    with pytest.raises(SystemExit, match=r'pip install.*viewer'):
        main(['--frames', '1'])


@pytest.mark.parametrize('args', [['--size', '0'], ['--scale', '0'], ['--fps', '0'],
                                 ['--entities', '-1'], ['--frames', '-1'], ['--seed', '-1']])
def test_viewer_validates_arguments_before_loading_pygame(args):
    from examples.viewer_pygame import main

    with pytest.raises(SystemExit) as caught:
        main(args)
    assert caught.value.code == 2
