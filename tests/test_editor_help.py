"""Help describes accepted data without constructing user code or requiring Qt."""
import subprocess
import sys

import pytest

from simworld import World
from simworld.registry import FieldInfo
from simworld.editor.desktop_model import parse_value
from simworld.editor.fields import coerce_value
from simworld.editor.help_content import field_help, format_help, layer_storage_help, preview


def test_help_content_import_keeps_optional_gui_dependencies_unloaded():
    subprocess.run([sys.executable, '-c',
                    'import sys; import simworld.editor.help_content; '
                    'assert not any(k.startswith(("PySide6", "dearpygui")) for k in sys.modules)'],
                   check=True)


@pytest.mark.parametrize('kind,type_name,text,expected', [
    ('float', 'float', '0.25', .25), ('int', 'int', '20', 20),
    ('bool', 'bool', 'false', False), ('text', 'str', 'idle', 'idle'),
    ('color', 'tuple', '[255, 128, 0]', (255, 128, 0)),
    ('list', 'list', '["food", "heat"]', ['food', 'heat']),
    ('json', 'dict', '{"amount": 5}', {'amount': 5}),
])
def test_examples_represent_values_accepted_by_actual_editor_parser(kind, type_name, text, expected):
    info = FieldInfo('value', type_name, meta={'widget': kind})
    assert format_help(kind, info)
    assert coerce_value(info, parse_value(kind, text)) == expected


def test_layer_storage_explains_scalar_and_vector_shapes_and_dotted_names():
    world = World(3, 2)
    world.define_layer('heat', dtype='float32')
    world.define_layer('heat.vector', dtype='int16', shape=(2,))
    scalar = layer_storage_help(world.layers['heat'])
    assert 'float32' in scalar and '4 bytes' in scalar and 'one number/value per cell' in scalar
    vector = field_help('layer.heat.vector.min', 'json', world=world)
    assert 'int16' in vector and '2 bytes' in vector and '(2,)' in vector
    assert 'float32' not in vector and 'null' in vector


def test_readonly_resource_help_does_not_instruct_enter_to_apply():
    text = field_help('resource.rng', 'readonly', readonly=True)
    assert 'PCG64' in text and 'seed' in text and 'Read-only' in text
    assert 'Apply or Enter' not in text and 'JSON data' not in text


def test_limits_choices_defaults_and_dictionary_syntax_explain_validation():
    info = FieldInfo('value', 'int', 3, min=1, max=9, tooltip='An energy amount')
    text = format_help('choice', info, (1, 3, 9))
    assert all(part in text for part in ('An energy amount', '1 (inclusive)', '9 (inclusive)',
                                         'Registered default: 3', 'Available values: 1, 3, 9'))
    assert 'JSON object' in format_help('json', FieldInfo('params', 'dict', {}))


def test_help_default_preview_never_calls_repr_or_a_factory():
    class Deferred:
        def __repr__(self):
            raise AssertionError('Help must not execute user repr')
        def __call__(self):
            raise AssertionError('Help must not call a factory')
    value = Deferred()
    assert preview(value) == 'a value of type Deferred'
    assert 'Deferred' in format_help('json', FieldInfo('data', 'object', value))
