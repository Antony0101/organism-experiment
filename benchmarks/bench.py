"""Repeatable demo, walkers and fields benchmarks; timings are machine-specific.

Run: python benchmarks/bench.py --steps 200 --repeats 3
Every repeat builds a fresh world from the same seed. Construction and warmup
are excluded from measured time. --profile includes scheduler timing overhead.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import platform
from statistics import median
import sys
from time import perf_counter

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
from simworld import Brain, Mover, Position, World, __version__, worldgen
from examples.demo_water_mud import build_world

SCENARIOS = ("demo", "walkers", "fields")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=("all", *SCENARIOS), default="all")
    parser.add_argument("--size", type=int, default=200)
    parser.add_argument("--entities", type=int, default=1000)
    parser.add_argument("--warmup", type=int, default=20)
    parser.add_argument("--steps", type=int, default=200)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--profile", action="store_true", help="print median system ms/measured step")
    args = parser.parse_args(argv)
    if args.size <= 0 or args.steps <= 0 or args.repeats <= 0:
        parser.error("--size, --steps and --repeats must be positive")
    if args.entities < 0 or args.warmup < 0 or args.seed < 0:
        parser.error("--entities, --warmup and --seed must be non-negative")
    return args


def build_scenario(name, *, size=200, entities=1000, seed=7):
    """Fields uses the demo's terrain/food recipe with no entity instances."""
    if name in ("demo", "fields"):
        return build_world(size, entities if name == "demo" else 0, seed)
    if name != "walkers":
        raise ValueError(f"Unknown scenario {name!r}; choose one of {SCENARIOS}.")
    world = World(size, size, seed=seed, modules=("movement",))
    world.define_terrain("land", 0)
    world.fill_terrain("land")
    for x, y in worldgen.random_positions(world, entities):
        world.spawn(Position(x, y), Mover(), Brain.of("random_walk"))
    return world


def measure(name, *, size=200, entities=1000, seed=7, warmup=20, steps=200,
            repeats=3, profile=False):
    """Return samples and medians; each timing interval covers only world.run."""
    if min(size, steps, repeats) <= 0 or min(entities, seed, warmup) < 0:
        raise ValueError("Invalid benchmark dimensions, counts or seed.")
    samples = []
    for repeat in range(1, repeats + 1):
        world = build_scenario(name, size=size, entities=entities, seed=seed)
        initial_population = world.count()
        world.run(warmup)
        measured_population = world.count()
        world.scheduler.profile = profile
        world.scheduler.timings.clear()
        started = perf_counter()
        world.run(steps)
        elapsed = perf_counter() - started
        if elapsed <= 0:
            raise RuntimeError("Measured interval was not positive; increase --steps.")
        samples.append({
            "repeat": repeat, "elapsed_seconds": elapsed,
            "steps_per_second": steps / elapsed,
            "initial_population": initial_population,
            "measured_start_population": measured_population,
            "final_population": world.count(), "final_tick": world.tick,
            "profile_ms_per_step": {
                key: seconds * 1000 / steps for key, seconds in world.scheduler.timings.items()
            },
        })
    names = sorted({key for sample in samples for key in sample["profile_ms_per_step"]})
    return {
        "scenario": name, "samples": samples,
        "median_steps_per_second": median(sample["steps_per_second"] for sample in samples),
        "median_seconds": median(sample["elapsed_seconds"] for sample in samples),
        "profile_ms_per_step": {
            key: median(sample["profile_ms_per_step"].get(key, 0) for sample in samples)
            for key in names
        },
    }


def machine_info():
    cpu = platform.processor() or "unknown"
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.partition(":")[2].strip()
                break
    except OSError:
        pass
    return {
        "machine": platform.platform(), "cpu": cpu, "logical_cpus": os.cpu_count(),
        "affinity_cpus": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
        "python": platform.python_version(), "numpy": np.__version__, "simworld": __version__,
    }


def main(argv=None):
    args = parse_args(argv)
    info = machine_info()
    print(f"Machine: {info['machine']} | CPU: {info['cpu']}", flush=True)
    print(f"Logical CPUs: {info['logical_cpus']} | affinity CPUs: {info['affinity_cpus']}", flush=True)
    print(f"Python: {info['python']} | NumPy: {info['numpy']} | simworld: {info['simworld']}", flush=True)
    print(f"size={args.size}x{args.size} entities={args.entities} warmup={args.warmup} "
          f"steps={args.steps} repeats={args.repeats} seed={args.seed} profile={args.profile}", flush=True)
    names = SCENARIOS if args.scenario == "all" else (args.scenario,)
    for name in names:
        result = measure(name, size=args.size, entities=args.entities, seed=args.seed,
                         warmup=args.warmup, steps=args.steps, repeats=args.repeats, profile=args.profile)
        for sample in result["samples"]:
            print(f"{name} repeat {sample['repeat']}: {sample['steps_per_second']:.2f} steps/s "
                  f"({sample['elapsed_seconds']:.6f}s) tick={sample['final_tick']} "
                  f"population={sample['initial_population']}->{sample['measured_start_population']}"
                  f"->{sample['final_population']}", flush=True)
        print(f"{name} median: {result['median_steps_per_second']:.2f} steps/s "
              f"({1000 * result['median_seconds'] / args.steps:.3f} ms/step)", flush=True)
        for system, milliseconds in sorted(result["profile_ms_per_step"].items(), key=lambda item: (-item[1], item[0])):
            print(f"  {system}: {milliseconds:.6f} ms/step", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
