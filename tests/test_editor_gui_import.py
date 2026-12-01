from pathlib import Path
import subprocess
import sys


def test_gui_module_missing_optional_dependency_gives_install_advice():
    script = '''
import sys
class MissingDPG:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] == 'dearpygui':
            raise ModuleNotFoundError('missing optional GUI', name='dearpygui')
sys.meta_path.insert(0, MissingDPG())
try:
    import simworld.editor.gui_dpg
except ImportError as exc:
    assert "The editor window needs Dear PyGui: pip install 'simworld[editor]'" in str(exc), str(exc)
else:
    raise AssertionError('GUI import unexpectedly succeeded')
'''
    result = subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
                            text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
