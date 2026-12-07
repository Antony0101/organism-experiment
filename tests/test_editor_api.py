import os
from pathlib import Path
import subprocess
import sys


def test_editor_exports_all_implemented_public_names_and_no_future_workflows():
    import simworld.editor as editor
    from simworld.editor import (commands, commands_world, commands_authoring, commands_inspector, errors,
                                fields, hierarchy, log, schema, state, viewport, inspector, session)
    modules = (commands, commands_world, commands_authoring, commands_inspector, errors, fields, hierarchy,
               log, schema, state, viewport, inspector, session)
    expected = {name for module in modules
                for name in module.__all__}
    assert set(editor.__all__) == expected
    for module in modules:
        for name in module.__all__:
            assert getattr(editor, name) is getattr(module, name)
    assert not hasattr(editor, "EditorApp")


def test_editor_root_import_is_headless_in_a_fresh_process():
    script = '''
import sys
class BlockGUI:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'pygame', 'dearpygui'}:
            raise AssertionError(fullname)
sys.meta_path.insert(0, BlockGUI())
from simworld.editor import CommandStack, CreateEntity, SetField, Brush, SchemaStore, WorldSnapshot, LogModel
from simworld import Position, World
w, stack = World(), CommandStack()
create = stack.execute(w, CreateEntity([Position(1, 2)]))
stack.execute(w, SetField(create.entity, Position, 'x', 3))
stack.undo(w)
assert w.nearby((1, 2), 0) == [create.entity]
assert 'simworld.editor.scenes' not in sys.modules
'''
    result = subprocess.run([sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1],
                            env={**os.environ}, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
