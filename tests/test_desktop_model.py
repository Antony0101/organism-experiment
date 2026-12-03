import subprocess
import sys

import pytest

from simworld.editor.desktop_model import parse_value, value_text, action_availability
from simworld.editor import EditorSession, ValidationError


def test_exact_ids_structured_data_and_invalid_numbers():
    entity = (2**32 - 1) << 32 | 123
    assert parse_value("entity", str(entity)) == entity
    assert parse_value("json", value_text("json", {"x": [1, 2]})) == {"x": [1, 2]}
    for kind, value in [("float", "nan"), ("int", "1.5"), ("bool", "maybe"), ("json", "NaN")]:
        with pytest.raises(ValidationError):
            parse_value(kind, value)


def test_mode_availability_and_headless_import():
    session = EditorSession()
    assert action_availability(session)["author"]
    session.play()
    assert not action_availability(session)["author"]
    subprocess.run([sys.executable, "-c", "import sys; import simworld.editor.desktop_model; "
                    "assert not any(n.startswith(('PySide6','dearpygui','pygame')) for n in sys.modules)"], check=True)


def test_schema_preflight_rejects_loss_prefabs_and_python_types(clean_components):
    from simworld.editor.desktop_model import schema_preflight
    from simworld.editor.schema import ComponentSchema, FieldSchema
    from simworld.registry import COMPONENTS
    from simworld.editor.errors import SchemaError
    session = EditorSession()
    original = ComponentSchema("NativeStats", [FieldSchema("speed", "float", 4)])
    session.define_schema(original)
    session.create_entity([COMPONENTS.get("NativeStats").cls()])
    with pytest.raises(ValidationError):
        schema_preflight(session, ComponentSchema("NativeStats", [FieldSchema("speed", "float", 0, max=2)]))
    with pytest.raises(ValidationError):
        schema_preflight(session, ComponentSchema("NativeStats", []))
    session.world.define_prefab("stats", {"NativeStats": {"speed": 2}})
    with pytest.raises(ValidationError, match="prefab"):
        schema_preflight(session, original)
    with pytest.raises(SchemaError):
        schema_preflight(session, ComponentSchema("Position", []))
