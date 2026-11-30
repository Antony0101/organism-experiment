"""Minimal live view of the public engine renderer (requires the viewer extra).

Run: python examples/viewer_pygame.py
Space pauses/resumes; Escape or closing the window quits. One simulation step
runs per displayed frame while playing. This is an optional example, not the
planned scene editor. --frames bounds a smoke run; zero runs until closed.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from simworld import render_rgb
from examples.demo_water_mud import build_world


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, default=80)
    parser.add_argument("--entities", type=int, default=100)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--scale", type=int, default=5)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--frames", type=int, default=0, help="frame limit;0 means until closed")
    args = parser.parse_args(argv)
    if args.size <= 0 or args.scale <= 0 or args.fps <= 0:
        parser.error("--size, --scale and --fps must be positive")
    if args.entities < 0 or args.seed < 0 or args.frames < 0:
        parser.error("--entities, --seed and --frames must be non-negative")
    try:
        import pygame
    except ImportError as exc:
        raise SystemExit("Install the optional viewer: python -m pip install -e '.[viewer]'") from exc

    try:
        pygame.display.init()
        screen = pygame.display.set_mode((args.size * args.scale, args.size * args.scale))
        clock = pygame.time.Clock()
        world = build_world(args.size, args.entities, args.seed)
        running, paused, frames = True, False, 0
        while running and (args.frames == 0 or frames < args.frames):
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        running = False
                    elif event.key == pygame.K_SPACE:
                        paused = not paused
            if not running:
                break
            if not paused:
                world.step()
            rgb = render_rgb(world, scale=args.scale)
            surface = pygame.surfarray.make_surface(rgb.transpose(1, 0, 2))
            screen.blit(surface, (0, 0))
            pygame.display.set_caption(
                f"simworld | tick {world.tick} | population {world.count()} | "
                f"{'paused' if paused else 'playing'}"
            )
            pygame.display.flip()
            frames += 1
            clock.tick(args.fps)
    except pygame.error as exc:
        raise SystemExit(f"Could not open or update pygame display: {exc}") from exc
    finally:
        pygame.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
