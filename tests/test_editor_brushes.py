import pytest

from simworld.editor.errors import ValidationError


@pytest.mark.parametrize("kw", [{"radius": -1}, {"radius": 513}, {"radius": float("nan")}, {"shape": "triangle"}, {"mode": "multiply"}])
def test_brush_validation(kw):
    from simworld.editor.commands_world import Brush
    with pytest.raises(ValidationError):
        Brush(**kw)


def test_brush_footprints_use_cell_centres_clip_and_include_containing_cell():
    from simworld.editor.commands_world import brush_cells
    assert brush_cells("circle", 1.1, 2.1, 0, 7, 3) == [(1, 2)]
    assert brush_cells("square", .5, .5, 1, 7, 3) == [(0, 0), (1, 0), (0, 1), (1, 1)]
    assert brush_cells("circle", .5, .5, 1, 7, 3) == [(0, 0), (1, 0), (0, 1)]
    assert brush_cells("circle", -2, -2, 0, 7, 3) == []
    cells = brush_cells("square", 6.9, 2.9, 512, 7, 3)
    assert len(cells) == 21 and len(set(cells)) == 21
