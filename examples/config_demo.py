"""Advance a data-only world recipe, optionally writing a final PNG.

Run: python examples/config_demo.py --steps 100 --out out/config-final.png
A recipe builds a new world at tick zero. Use World.save/load for continuation
of existing state; this script delegates all world setup to the JSON recipe.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from simworld import save_frame, world_from_config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", nargs="?", type=Path,
                        default=Path(__file__).with_name("config_world.json"),
                        help="JSON recipe (default: the shipped config_world.json)")
    parser.add_argument("--steps", type=int, default=100)
    parser.add_argument("--out", type=Path, help="optional final PNG path")
    args = parser.parse_args(argv)
    if args.steps < 0:
        parser.error("--steps must be non-negative")
    world = world_from_config(args.config)
    print("tick population", flush=True)
    print(world.tick, world.count(), flush=True)
    world.run(args.steps)
    if args.steps:
        print(world.tick, world.count(), flush=True)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        save_frame(world, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
