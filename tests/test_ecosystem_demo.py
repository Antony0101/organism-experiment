"""The blueprint's data-driven ecosystem and its headless entry point."""

from dataclasses import asdict
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np

from examples.demo_water_mud import build_world
from simworld import BUILTIN_MODULES
from simworld.render import render_rgb
from tests.test_render import decode_test_png


def test_builder_defaults_match_the_blueprint_ecosystem():
    world = build_world()
    assert (world.width, world.height, world.settings.seed, world.settings.cell_size) == (200, 200, 42, 10.0)
    assert list(world.modules) == ["core", *BUILTIN_MODULES]
    assert world.count() == world.count("Reproduction") == 300
    assert world.module_options("reproduction")["max_population"] == 3000
    assert [terrain.to_dict() for terrain in world.terrains.by_id.values()] == [
        {"name": "water", "id": 0, "move_cost": 4.0, "passable": True,
         "color": [35, 85, 170], "props": {"fertility": 0.0, "char": "~"}},
        {"name": "mud", "id": 1, "move_cost": 2.5, "passable": True,
         "color": [120, 90, 55], "props": {"fertility": 1.4, "char": ":"}},
        {"name": "land", "id": 2, "move_cost": 1.0, "passable": True,
         "color": [95, 140, 70], "props": {"fertility": 0.8, "char": "."}},
    ]
    field = world.layers["nutrients"]
    assert (field.kind, field.default, field.min, field.max, field.diffusion_rate) == ("field", 0.6, 0.0, 3.0, 0.04)
    assert field.props == {"regrow": 0.008, "regrow_by": "fertility", "diffuse_on": ["mud", "land"]}
    assert field.color == (60, 255, 90)
    assert field.tooltip == "food: regrows on mud/land, spreads slowly"
    np.testing.assert_array_equal(field.data, 0.6 * world.terrains.mask(["mud", "land"]))
    assert set(np.unique(world.layers["terrain"].data)) == {0, 1, 2}
    assert world.prefabs == {"forager": {
        "Position": {},
        "Energy": {"value": 40.0, "max": 100.0},
        "Metabolism": {"basal": 0.3, "diet": {"nutrients": 3.0}},
        "Mover": {"speed": 1.2},
        "Brain": {"kind": "seek_field", "params": {"field": "nutrients", "radius": 3, "bite": 1.0}},
        "Reproduction": {"threshold": 60.0, "cost": 5.0, "offspring_energy": 25.0,
                         "cooldown": 15.0, "mutation_rate": 0.08},
        "Genome": {"genes": {"Mover.speed": 1.2, "Metabolism.basal": 0.3}},
        "Age": {"lifespan": 250.0},
        "Appearance": {"color": (255, 240, 120), "size": 1},
    }}
    for _, position, energy, age in world.query("Position", "Energy", "Age"):
        assert 0 <= position.x < world.width and 0 <= position.y < world.height
        assert 20 <= energy.value < 70 and 0 <= age.value < 200


def test_builder_is_seeded_and_world_data_is_independent():
    first = build_world(20, 8, seed=7)
    second = build_world(20, 8, seed=7)
    different = build_world(20, 8, seed=8)
    for name, layer in first.layers.items():
        np.testing.assert_array_equal(layer.data, second.layers[name].data)
        assert not np.shares_memory(layer.data, second.layers[name].data)
    assert not np.array_equal(first.layers["terrain"].data, different.layers["terrain"].data)
    assert first.entities() == second.entities()
    for entity in first.entities():
        assert {name: asdict(value) for name, value in first.components_of(entity).items()} == {
            name: asdict(value) for name, value in second.components_of(entity).items()
        }
    assert first.rng.bit_generator.state == second.rng.bit_generator.state
    first.get(first.entities()[0], "Genome").genes["Mover.speed"] = 9
    assert second.get(second.entities()[0], "Genome").genes["Mover.speed"] == 1.2


def test_ecosystem_completes_1000_steps_with_bounded_population_and_finite_state():
    world = build_world(20, 8, seed=7)
    cap = 12
    world.module_options("reproduction")["max_population"] = cap
    births = []

    @world.on("born")
    def record_birth(owner, event):
        births.append(event.child)

    peak = world.count()
    started = perf_counter()
    for _ in range(1000):
        world.step()
        population = world.count()
        peak = max(peak, population)
        assert population == world.count("Reproduction") <= cap
        for _, position, energy, genome in world.query("Position", "Energy", "Genome"):
            assert np.isfinite([position.x, position.y, energy.value, *genome.genes.values()]).all()
            assert 0 <= position.x < world.width and 0 <= position.y < world.height
            assert 0 < energy.value <= energy.max
        for layer in world.layers.values():
            assert np.isfinite(layer.data).all()
        assert (0 <= world.layers["nutrients"].data).all()
        assert (world.layers["nutrients"].data <= 3).all()
        assert (world.layers["nutrients"].data[world.terrains.mask("water")] == 0).all()
    assert world.tick == 1000 and world.time == 1000
    assert births and peak == cap
    print(f"1000-step ecosystem: ticks={world.tick} final_population={world.count()} "
          f"peak_population={peak} cap={cap} births={len(births)} "
          f"positions=bounded energy=finite fields=finite elapsed={perf_counter() - started:.3f}s")


def test_headless_cli_reports_every_25_ticks_and_saves_initial_and_final_pngs(tmp_path):
    output = tmp_path / "frames"
    script = Path(__file__).resolve().parents[1] / "examples" / "demo_water_mud.py"
    result = subprocess.run(
        [sys.executable, str(script), "--steps", "26", "--out", str(output),
         "--size", "12", "--organisms", "0", "--seed", "7"],
        cwd=tmp_path, capture_output=True, text=True, check=True,
    )
    rows = result.stdout.splitlines()
    assert rows[0].split() == ["tick", "pop", "mean_energy", "mean_speed_gene", "food"]
    assert [int(row.split()[0]) for row in rows[1:]] == [0, 25, 26]
    for row in rows[1:]:
        tick, population, mean_energy, mean_speed, food = map(float, row.split())
        assert population == mean_energy == mean_speed == 0
        assert np.isfinite([tick, food]).all()
    assert {path.name for path in output.iterdir()} == {
        "frame_0000.png", "frame_0025.png", "frame_0026.png", "final.png",
    }
    for path in output.iterdir():
        assert decode_test_png(path.read_bytes()).shape == (12, 12, 3)
    world = build_world(12, 0, seed=7)
    np.testing.assert_array_equal(decode_test_png((output / "frame_0000.png").read_bytes()), render_rgb(world))
    world.run(26)
    np.testing.assert_array_equal(decode_test_png((output / "final.png").read_bytes()), render_rgb(world))


def test_cli_population_cap_controls_the_running_ecosystem(tmp_path):
    script = Path(__file__).resolve().parents[1] / "examples" / "demo_water_mud.py"
    result = subprocess.run(
        [sys.executable, str(script), "--steps", "50", "--out", str(tmp_path / "frames"),
         "--size", "20", "--organisms", "8", "--seed", "7", "--max-population", "12"],
        cwd=tmp_path, capture_output=True, text=True, check=True,
    )
    rows = [row.split() for row in result.stdout.splitlines()[1:]]
    assert [int(row[0]) for row in rows] == [0, 25, 50]
    populations = [int(row[1]) for row in rows]
    assert populations[0] == 8 and max(populations) > 8
    assert all(population <= 12 for population in populations)
    assert np.isfinite(np.array(rows, dtype=float)).all()
