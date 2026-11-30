# Measuring the engine

[benchmarks/bench.py](../benchmarks/bench.py) measures three repeatable workloads.
Run from the repository root:

```bash
.venv/bin/python benchmarks/bench.py --steps 200 --repeats 3
```

Defaults are a 200×200 world, 1,000 requested entities, seed 7, 20 warmup steps,
200 measured steps and three repeats per scenario. The command prints OS/CPU,
visible CPU counts, Python/NumPy/package versions, all controls, individual
samples and medians. No speed threshold is used as a correctness test.

## Scenarios

| Name | Workload |
| --- | --- |
| demo | The water/mud/land ecosystem with seek-field foragers, nutrients, metabolism, ageing and reproduction |
| walkers | Flat land with random-walk brains, Position/Mover and the core action/spatial pipeline; no fields or metabolism |
| fields | The ecosystem's terrain/food recipe with zero entity instances; builtin entity systems remain registered but have empty stores |

The fields scenario intentionally ignores --entities. Demo and walkers start
with that many entities; demo population can change. Each sample reports the
initial, after-warmup and final population so the changing workload is visible.

## Timing boundaries

Every repeat builds a fresh world using the same seed and control values.
Construction and warmup complete before the timer starts. Only world.run(steps)
is measured. Reporting and profile aggregation happen after the timer stops.
The final tick is warmup + steps, and simulation state is never reused across
repeats. The summary reports the median sampled rate and median elapsed time
per measured step.

All randomness comes from the world's generator. Verification compares repeated
world state with a manual run and confirms that profiling does not change the
serialized state or RNG sequence. Timings themselves depend on hardware, CPU
load, frequency scaling, interpreter/NumPy versions and instrumentation overhead.
Compare matching controls on the same environment; do not treat the reference
blueprint's timings as expected results for this checkout.

## Controls and profiling

For a small smoke run or one scenario:

```bash
.venv/bin/python benchmarks/bench.py --scenario walkers --size 40 --entities 50 --warmup 5 --steps 20 --repeats 2
```

--scenario selects all, demo, walkers or fields. --size, --entities, --seed,
--warmup, --steps and --repeats control the workload. Size, measured steps and
repeat count must be positive; other counts and seed must be nonnegative.

```bash
.venv/bin/python benchmarks/bench.py --scenario demo --profile
```

--profile enables scheduler timing only after warmup, clears previous timings and
reports median system milliseconds per measured step. These system times exclude
event dispatch, command work outside each timed system and other loop overhead;
they do not have to sum to total wall time. Profiling overhead is included in
that run's wall-clock result, so keep profiled and unprofiled results separate.

## Local baseline

Step 108 retained its actual default-run output in
[out/bench_step108.txt](../out/bench_step108.txt). Generated frames under out/ are
ignored by Git; benchmark text logs remain available for version control and
review. Fresh core/test installs passed Step 109; the Phase 6 delivery gate passed Step 110.
Its separate default rerun is retained in [out/bench_step110.txt](../out/bench_step110.txt):
medians 9.96 demo, 26.64 walkers and 337.73 fields steps/second on the same versions.
These are separate observed runs; no optimization or speed comparison is claimed.

The 2026-11-30 run used Linux WSL2 kernel 5.15.167.4, an AMD Ryzen 5 5500U,
12 visible/affinity CPUs, Python 3.12.3, NumPy 2.5.4 and simworld 0.1.0. With the
default controls above, measured medians were:

| Scenario | Steps/second | Milliseconds/step |
| --- | ---: | ---: |
| demo | 10.82 | 92.453 |
| walkers | 26.63 | 37.551 |
| fields | 530.16 | 1.886 |

All samples ended at tick 220. Demo population was 1000 initially, 1226 after
warmup and 1000 at the end in each repeat; walkers stayed at 1000 and fields at
zero. These describe this run's actual workload and timings. No engine
optimization was made in Step 108.

A separate [profile sample](../out/bench_profile_step108.txt) used demo with
5 warmup steps, 20 measured steps and one repeat. Its shorter, instrumented run
demonstrates the profile output and is not compared with the default medians.
