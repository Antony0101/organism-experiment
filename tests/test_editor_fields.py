"""Headless field descriptions and shared edit validation."""

import importlib
import subprocess
import sys
import typing as t

import pytest

from simworld import SimWorldError
from simworld.registry import FieldInfo


@pytest.mark.parametrize("value,expected", [
    (float, "float"), ("'dict[str, t.Any]'", "dict"),
    ('"tuple[float, float]"', "tuple"), ("typing.Optional[float]", "float"),
    ("float | None", "float"), ("None | builtins.INT", "int"),
    ("typing.Union[None, str]", "str"), ("t.Any", "any"),
    ("package.Vec3", "Vec3"), ("Entity", "Entity"),
    (t.Optional[float], "float"), (dict[str, t.Any], "dict"),
])
def test_type_names_are_normalized(value, expected):
    from simworld.editor.fields import normalize_type

    assert normalize_type(value) == expected


def test_editor_error_hierarchy():
    errors = importlib.import_module("simworld.editor.errors")
    assert issubclass(errors.EditorError, SimWorldError)
    for name in ("ValidationError", "EditorModeError", "SceneError", "ProjectError", "SchemaError"):
        assert issubclass(getattr(errors, name), errors.EditorError)


def test_widget_precedence_registration_and_fallback(monkeypatch):
    from simworld.editor import fields

    assert fields.WIDGET_KINDS == (
        "float", "int", "bool", "text", "color", "vec2", "tuple", "entity",
        "choice", "list", "json", "readonly",
    )
    expected = {"float": "float", "int": "int", "bool": "bool", "str": "text",
                "tuple": "tuple", "list": "list", "dict": "json", "Entity": "entity",
                "any": "json", "Unrecognized": "json"}
    for name, kind in expected.items():
        assert fields.widget_kind(FieldInfo("value", name)) == kind
    fi = FieldInfo("value", "float", meta={"choices": [1, 2]})
    assert fields.widget_kind(fi) == "choice"
    assert fields.field_choices(fi) == (1, 2)
    fi.meta["widget"] = "readonly"
    assert fields.widget_kind(fi) == "readonly"
    monkeypatch.setattr(fields, "_WIDGETS", fields._WIDGETS.copy())
    fields.register_field_widget("vendor.Vec3", "vec2")
    assert fields.widget_kind(FieldInfo("point", "Vec3")) == "vec2"
    assert fields.field_choices(FieldInfo("point", "float")) == ()
    with pytest.raises(fields.ValidationError, match="widget"):
        fields.register_field_widget("Vec3", "not-a-widget")
    fi.meta["widget"] = "not-a-widget"
    with pytest.raises(fields.ValidationError, match="widget"):
        fields.widget_kind(fi)


def test_fields_and_errors_import_without_graphics():
    script = '''
import importlib.abc, sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'dearpygui', 'pygame'}:
            raise AssertionError(fullname)
sys.meta_path.insert(0, Block())
import simworld.editor.errors, simworld.editor.fields
import simworld.editor.state, simworld.editor.commands
import simworld.editor.hierarchy
assert not any(n.startswith(('dearpygui','pygame')) for n in sys.modules)
'''
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("fi,value,expected", [
    (FieldInfo("v", "float"), 3, 3.0),
    (FieldInfo("v", "int"), 3.0, 3),
    (FieldInfo("v", "Entity"), 2**60 + 1, 2**60 + 1),
    (FieldInfo("v", "bool"), 1, True), (FieldInfo("v", "bool"), 0, False),
    (FieldInfo("v", "str"), "hello", "hello"),
    (FieldInfo("v", "tuple", (1, 2)), [3, 4], (3, 4)),
    (FieldInfo("v", "tuple", (1.0, 2.0)), [3, 4], (3.0, 4.0)),
    (FieldInfo("v", "tuple", meta={"widget": "vec2"}), [1, 2], (1.0, 2.0)),
    (FieldInfo("v", "tuple", meta={"widget": "color"}), [0.2, 127.8, 255], (0, 128, 255)),
    (FieldInfo("v", "list"), (1, {"x": 2}), [1, {"x": 2}]),
    (FieldInfo("v", "dict[str, float]"), {"x": 2}, {"x": 2}),
    (FieldInfo("v", "Unknown"), [1, None, True], [1, None, True]),
    (FieldInfo("v", "str", meta={"choices": ["a", "b"]}), "a", "a"),
])
def test_coercion_returns_normalized_values_and_types(fi, value, expected):
    from simworld.editor.fields import coerce_value

    result = coerce_value(fi, value)
    assert result == expected and type(result) is type(expected)
    if isinstance(result, tuple):
        assert [type(x) for x in result] == [type(x) for x in expected]


@pytest.mark.parametrize("fi,value", [
    (FieldInfo("v", "float"), True), (FieldInfo("v", "float"), "3"),
    (FieldInfo("v", "float"), float("nan")), (FieldInfo("v", "float"), float("inf")),
    (FieldInfo("v", "int"), 1.5), (FieldInfo("v", "int"), False),
    (FieldInfo("v", "Entity"), -1), (FieldInfo("v", "Entity"), 1.2),
    (FieldInfo("v", "bool"), "false"), (FieldInfo("v", "bool"), 2),
    (FieldInfo("v", "str"), 1),
    (FieldInfo("v", "tuple", (1, 2)), [1]),
    (FieldInfo("v", "tuple", (1, 2)), [1, 2.1]),
    (FieldInfo("v", "tuple", meta={"widget": "vec2"}), [1, 2, 3]),
    (FieldInfo("v", "tuple", meta={"widget": "vec2"}), [True, 2]),
    (FieldInfo("v", "tuple", meta={"widget": "color"}), [1, 2, 256]),
    (FieldInfo("v", "list"), "[1]"), (FieldInfo("v", "dict"), []),
    (FieldInfo("v", "any"), object()), (FieldInfo("v", "dict"), {"x": float("nan")}),
    (FieldInfo("v", "str", meta={"choices": ["a"]}), "b"),
    (FieldInfo("v", "int", meta={"widget": "readonly"}), 1),
    (FieldInfo("v", "int", min=0, max=3), 4),
])
def test_invalid_edits_raise_labeled_validation_errors(fi, value):
    from simworld.editor.fields import coerce_value
    from simworld.editor.errors import ValidationError

    with pytest.raises(ValidationError, match="Health.amount"):
        coerce_value(fi, value, label="Health.amount")


def test_clamping_keeps_types_bounds_and_inputs_independent():
    from simworld.editor.fields import coerce_value
    from simworld.editor.errors import ValidationError

    fi = FieldInfo("v", "int", min=0.5, max=3.5)
    assert coerce_value(fi, -10, clamp=True) == 1
    value = coerce_value(fi, 10, clamp=True)
    assert value == 3 and type(value) is int
    value = coerce_value(FieldInfo("v", "float", max=2), 9, clamp=True)
    assert value == 2.0 and type(value) is float
    assert coerce_value(FieldInfo("v", "Entity"), -2, clamp=True) == 0
    color = FieldInfo("v", "tuple", meta={"widget": "color"})
    assert coerce_value(color, [-10, 1, 300], clamp=True) == (0, 1, 255)
    with pytest.raises(ValidationError):
        coerce_value(FieldInfo("v", "int", min=0.1, max=0.9), 2, clamp=True)
    original = [{"x": [1]}]
    result = coerce_value(FieldInfo("v", "list"), original)
    result[0]["x"].append(2)
    assert original == [{"x": [1]}]


def test_color_rounding_and_numeric_choices_still_respect_bounds():
    from simworld.editor.fields import coerce_value
    from simworld.editor.errors import ValidationError

    color = FieldInfo("v", "tuple", min=0.5, max=1.5, meta={"widget": "color"})
    with pytest.raises(ValidationError):
        coerce_value(color, [0.5, 1.5, 1])
    assert coerce_value(color, [0.5, 1.5, 1], clamp=True) == (1, 1, 1)
    choice = FieldInfo("v", "int", min=3, meta={"choices": [1, 2, 3]})
    with pytest.raises(ValidationError):
        coerce_value(choice, 1)
    assert coerce_value(choice, 1, clamp=True) == 3
    with pytest.raises(ValidationError):
        coerce_value(choice, True)
