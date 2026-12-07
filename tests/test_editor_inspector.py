import pytest

from simworld import World, Position, Appearance
from simworld.registry import COMPONENTS, component, prop
from simworld.editor import CommandStack, ValidationError
from tests.editor_helpers import state, roundtrip


def test_entity_inspector_core_order_runtime_hidden_and_addable(world):
    from simworld.editor.inspector import inspect_entity, entity_choices
    from simworld.brains import Brain
    from simworld.components import Parent
    entity = world.spawn(Position(2, 3), Appearance(), Brain(), Parent(), name="Agent")
    model = inspect_entity(world, entity)
    assert model.entity == entity and model.name == "Agent" and model.parent == 0
    assert [p.name for p in model.components[:3]] == ["Appearance", "Parent", "Position"]
    brain = next(p for p in model.components if p.name == "Brain")
    assert "policy" not in [f.name for f in brain.fields]
    assert set(model.addable) == set(COMPONENTS.names()) - set(world.components_of(entity))
    assert entity_choices(world)[0] == (0, "(none)")
    assert entity_choices(world)[1] == (entity, f"Agent [{entity}]")
    parent = next(p for p in model.components if p.name == "Parent")
    assert parent.fields[0].choices == [(0, "(none)")]


def test_field_widgets_are_detached_and_commands_validate_clamp_and_roundtrip(clean_components):
    from simworld.editor.inspector import inspect_entity
    @component(category="user")
    class Editable:
        score: float = prop(1., min=0, max=5)
        kind: str = prop("a", choices=["a", "b"])
        payload: dict = prop(default_factory=dict)
        hidden: int = prop(0, serialize=False)
        frozen: int = prop(9, widget="readonly")
    world = World()
    entity = world.spawn(Editable(), Appearance())
    model = inspect_entity(world, entity)
    fields = {f.name: f for p in model.components for f in p.fields}
    assert fields["color"].value == [255, 255, 255]
    fields["color"].value[0] = 0
    fields["payload"].value["x"] = 1
    assert world.get(entity, Appearance).color == (255, 255, 255)
    assert world.get(entity, Editable).payload == {}
    assert fields["kind"].choices == ["a", "b"] and fields["score"].default == 1.
    assert "hidden" not in fields and fields["frozen"].readonly
    before = state(world)
    with pytest.raises(ValidationError):
        fields["score"].make_command(99)
    with pytest.raises(ValidationError):
        fields["frozen"].make_command(0)
    assert state(world) == before
    roundtrip(world, fields["score"].make_command(99, clamp=True))
    history = CommandStack()
    history.execute(world, fields["kind"].make_command("b"))
    assert world.get(entity, Editable).kind == "b"


def test_every_registered_builtin_component_can_be_inspected(world):
    from simworld.editor.inspector import inspect_entity
    for name, info in list(COMPONENTS.items()):
        entity = world.spawn(info.cls())
        panel = inspect_entity(world, entity).components[0]
        assert panel.name == name and panel.category == info.category
        assert [f.name for f in panel.fields] == [fi.name for fi in info.fields if fi.serialize]


def test_world_panel_order_metadata_readonly_and_row_commands(world):
    from simworld.editor.inspector import world_panel
    from simworld.editor.viewport import ViewportSettings
    from simworld import system
    @system(stage="input", order=-500, reads=("Position",), writes=("Energy",))
    def first(w):
        pass
    world.add_system(first)
    world.resources["counter"] = {"count": 1}
    panel = world_panel(world, ViewportSettings())
    assert (panel.width, panel.height, panel.tick) == (20, 20, 0)
    assert "terrain" not in [r.name for r in panel.layers]
    assert [r.name for r in panel.systems] == [s.name for s in world.scheduler.ordered()]
    assert [r.position for r in panel.systems] == list(range(len(panel.systems)))
    row = panel.systems[0]
    assert row.name == "first" and row.reads == ("Position",) and row.writes == ("Energy",)
    roundtrip(world, row.toggle_command(False))
    roundtrip(world, row.order_command(-900))
    roundtrip(world, next(r for r in panel.modules if r.name == "movement").toggle_command(False))
    roundtrip(world, next(r for r in panel.terrains if r.name == "land").edit_command(move_cost=3))
    roundtrip(world, next(r for r in panel.settings if r.name == "dt").make_command(0.5))
    readonly = next(r for r in panel.settings if r.name == "width")
    assert readonly.readonly
    with pytest.raises(ValidationError):
        readonly.make_command(100)
    protected = next(r for r in panel.resources if r.key == "tick")
    with pytest.raises(ValidationError):
        protected.make_command(4)
    resource = next(r for r in panel.resources if r.key == "counter")
    resource.value["count"] = 9
    assert world.resources["counter"] == {"count": 1}
    roundtrip(world, resource.make_command({"count": 2}))


def test_layer_and_prefab_panel_command_factories(world):
    from simworld.editor.inspector import world_panel, prefab_panel
    from simworld.editor.viewport import ViewportSettings
    world.define_layer("signal", default=0)
    row = next(r for r in world_panel(world, ViewportSettings()).layers if r.name == "signal")
    assert row.dtype == "float64" and row.shape == ()
    roundtrip(world, row.property_command("diffusion", .1))
    world.define_prefab("agent", {"Position": {}, "Appearance": {}})
    rows = prefab_panel(world, ["agent", "other"])
    assert len(rows) == 1 and rows[0].name == "agent" and rows[0].in_project
    assert rows[0].components == ["Appearance", "Position"]
    roundtrip(world, rows[0].spawn_command(position=(3, 4), name="spawned"))
