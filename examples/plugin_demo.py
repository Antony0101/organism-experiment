"""Load a toxin plugin into a 30x30 world and print observed survivors.

Run: python examples/plugin_demo.py --steps 60 --seed 7
Field evolution runs before basal metabolism, then poison damage runs at order5.
Energy exhausted by poison is noticed by metabolism on the next update. The
resulting death event uses the metabolism cause, 'starvation'.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from simworld import World, worldgen


def build_world(seed: int = 7) -> World:
    """Create twenty moving victims and the specified 10x10 poisoned patch."""
    world = World(30, 30, seed=seed, modules=("resources", "metabolism", "movement"))
    world.define_terrain("land", 0, color=(95, 140, 70))
    world.fill_terrain("land")
    world.load_plugins(Path(__file__).with_name("plugin_toxin"))
    world.layers["toxin"].data[10:20, 10:20] = 4.0
    world.define_prefab("victim", {
        "Position": {}, "Energy": {"value": 40, "max": 100},
        "Metabolism": {"basal": 0.2}, "Mover": {"speed": 1},
        "Brain": {"kind": "random_walk"}, "Toxin": {},
        "Appearance": {"color": (255, 220, 120)},
    })
    for x, y in worldgen.random_positions(world, 20):
        world.spawn_prefab("victim", **{"Position.x": x, "Position.y": y})
    return world


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", type=int, default=60)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args(argv)
    if args.steps < 0 or args.seed < 0:
        parser.error("--steps and --seed must be non-negative")
    world = build_world(args.seed)
    print("tick survivors", flush=True)
    print(world.tick, world.count(), flush=True)
    for _ in range(args.steps):
        world.step()
        if world.tick % 10 == 0 or world.tick == args.steps:
            print(world.tick, world.count(), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
