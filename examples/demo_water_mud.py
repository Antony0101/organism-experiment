"""Run the blueprint's water/mud/land ecosystem without a GUI.

From a source checkout::

    python examples/demo_water_mud.py --steps 300 --out out
    python examples/demo_water_mud.py --steps 1000 --size 20 --organisms 8 \
        --max-population 12 --seed 7 --out /tmp/ecosystem-frames

The builder retains the blueprint defaults. The optional CLI population cap
can make long headless exercises smaller; it must include the initial population.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

# Allow the documented direct invocation from an uninstalled source checkout.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from simworld import BUILTIN_MODULES, World, worldgen
from simworld.render import save_frame


def build_world(size: int = 200, organisms: int = 300, seed: int = 42) -> World:
    """Build the seeded ecosystem from BLUEPRINT.md §13.2."""
    w = World(size, size, seed=seed, modules=BUILTIN_MODULES, cell_size=10.0)
    w.define_terrain("water", 0, move_cost=4.0, color=(35, 85, 170), fertility=0.0, char="~")
    w.define_terrain("mud", 1, move_cost=2.5, color=(120, 90, 55), fertility=1.4, char=":")
    w.define_terrain("land", 2, move_cost=1.0, color=(95, 140, 70), fertility=0.8, char=".")
    worldgen.terrain_from_noise(w, [("water", 0.30), ("mud", 0.45), ("land", 1.0)], scale=48)
    w.define_field("nutrients", initial=0.6, max=3.0, regrow=0.008, regrow_by="fertility",
                   diffusion=0.04, diffuse_on=["mud", "land"], color=(60, 255, 90),
                   tooltip="food: regrows on mud/land, spreads slowly")
    w.layers["nutrients"].data *= w.terrains.mask(["mud", "land"])
    w.define_prefab("forager", {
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
    })
    w.modules["reproduction"].options["max_population"] = 3000
    for x, y in worldgen.random_positions(w, organisms):
        w.spawn_prefab("forager", **{"Position.x": x, "Position.y": y,
                                     "Energy.value": float(w.rng.uniform(20, 70)),
                                     "Age.value": float(w.rng.uniform(0, 200))})
    return w


def _report(world: World) -> None:
    population = world.count()
    energies = [energy.value for _, energy in world.query("Energy")]
    speeds = [genome.genes["Mover.speed"] for _, genome in world.query("Genome")]
    mean_energy = sum(energies) / len(energies) if energies else 0.0
    mean_speed = sum(speeds) / len(speeds) if speeds else 0.0
    food = float(world.layers["nutrients"].data.sum())
    print(f"{world.tick:4d} {population:4d} {mean_energy:11.3f} {mean_speed:15.3f} {food:12.3f}",
          flush=True)


def main(argv: list[str] | None = None) -> int:
    """Print statistics and save initial, 25-tick, and final PNG frames."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", type=int, default=300, help="ticks to run (default: 300)")
    parser.add_argument("--out", type=Path, default=Path("out"), help="PNG directory (default: out)")
    parser.add_argument("--size", type=int, default=200, help="world width and height (default: 200)")
    parser.add_argument("--organisms", type=int, default=300, help="initial population (default: 300)")
    parser.add_argument("--seed", type=int, default=42, help="world RNG seed (default: 42)")
    parser.add_argument("--max-population", type=int, default=3000,
                        help="reproduction cap, at least the initial population (default: 3000)")
    args = parser.parse_args(argv)
    if args.steps < 0:
        parser.error("--steps must be non-negative")
    if args.size <= 0:
        parser.error("--size must be positive")
    if args.organisms < 0:
        parser.error("--organisms must be non-negative")
    if args.max_population < args.organisms or args.max_population < 0:
        parser.error("--max-population must be non-negative and at least --organisms")
    if args.seed < 0:
        parser.error("--seed must be non-negative")

    world = build_world(args.size, args.organisms, args.seed)
    world.module_options("reproduction")["max_population"] = args.max_population
    args.out.mkdir(parents=True, exist_ok=True)
    print("tick pop mean_energy mean_speed_gene food", flush=True)
    _report(world)
    save_frame(world, args.out / f"frame_{world.tick:04d}.png")
    for _ in range(args.steps):
        world.step()
        if world.tick % 25 == 0 or world.tick == args.steps:
            _report(world)
            save_frame(world, args.out / f"frame_{world.tick:04d}.png")
    save_frame(world, args.out / "final.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
