# EV2-095 interaction performance decision

**Verified; no application performance change.** 7 December 2026.

Nine serial fresh processes measured all five native X11 windows at 1k, 3k and 10k entities. Each used two warmup cycles, seven measured cycles and three independent process repeats: **21 samples per metric/population**. Seed 88, Python 3.12.3, NumPy 2.5.4, Qt 6.12.1, uniform DPR 1; the recorded WSL2 host is shared, so timings include normal scheduling noise. Native search includes xdotool startup, IPC, text dispatch and observed row painting.

| Entities | Refresh + paint median / p95 (ms) | Native search median / p95 (ms) | Process RSS after construction through measurement (MiB) |
|---:|---:|---:|---:|
| 1,000 | 71.15 / 81.99 | 190.34 / 214.56 | 133.9–155.2 |
| 3,000 | 128.81 / 157.03 | 398.68 / 495.64 | 138.7–162.8 |
| 10,000 | 348.60 / 362.70 | 1182.54 / 1283.89 | 156.3–190.3 |

The measured cost grows with full hierarchy inspection, and synchronous text filtering is visibly expensive at 10k. No cache or debounce is introduced in this release. Direct Python world changes remain supported, so caching needs a reliable invalidation design; debouncing changes when filter results become visible. Both deserve a separately reviewed change with equivalent input semantics. This result sets a limit, not a speed improvement claim.

All nine workers preserved same-version world fingerprints, component store order, RNG, history, dirty state and tick. No timer ran during measurement; one explicit timeout produced one advance call. Eighteen canvas/tree before/after refresh pairs had exact QImage and saved PNG equality. These are stable content captures from the current source, excluding native chrome, and are not comparisons to the earlier UI.

Raw timings retain minimum/maximum and all samples; memory is whole-process RSS including oracle/caches, not per-window allocation. The [earlier baseline](interaction-baseline.md) predates delivered UI changes and cannot establish a causal speedup/regression. Physical monitor, Wayland, Windows and macOS behavior remains unverified.

[Complete result, worker/image hashes and source manifest](performance-decision-verification.json) · [Frozen source archive](../../docs/artifacts/editor-v2-scale095-source.tar.gz).

Reproduce on the recorded authenticated native helper:

```bash
/tmp/simworld-native-tools/run-native-x11 .venv/bin/python tools/desktop_interaction_benchmark.py \
  --output out/editor-v2/scale095-reproduction --populations 1000 3000 10000 \
  --configs all_five --warmup 2 --samples 7 --repeats 3 --seed 88 --archive-source
```
