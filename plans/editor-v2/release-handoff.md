# Editor v2 local release handoff

**EV2-001–100 complete: 100/100 steps.** Recorded 7 December 2026
(Asia/Calcutta). Package version remains **0.1.0**. This is the evidence-linked
local implementation handoff; no package publication or release tag is implied.

Install `.[desktop]` and run `simworld-desktop`, optionally followed by a project
directory or scene path. Open the other roles through **Window**. The
[desktop user guide](../../docs/desktop-guide.md) explains the controls and save
decisions; the [developer guide](../../docs/developer-guide.md) explains the APIs
and implementation. `simworld-editor` retains the Dear PyGui frontend.

## Delivered scope

Simulation, Entities, Components, Systems and World are independent native
windows sharing one session, selection, project, history and simulation clock.
The editor includes full hierarchy filtering/collapse with bounded row ranges,
validated instance/batch editing, references, Brain/rule tools, reviewed user-type
migrations, scene scheduling overrides, owned Python buffers/templates and
explicit saved-code activation. Viewport painting, region/box selection, group
movement, prefab batches and seeded generation have native-input acceptance.

Shared Undo/Redo, reversible Preview/Restore, guarded document replacement,
recoverable supported saves, startup/edit recovery, layout presets, keyboard
workflows and readable theme/font preferences are delivered. Buffer text,
committed scene state, saved Python and applied Python have distinct ownership
and save meanings.

## Final evidence

| Gate | Newly observed result | Evidence |
|---|---|---|
| Complete regression | **3,702 passed; 0 failed; 0 skipped; 624.51 s** | [Full command, environment, reports and source hashes](release-regression-verification.json) |
| Native release workflows | **10 pytest checks passed; nine native reports; 102 assertion groups; 302.22 s** | [Fresh workflow reports and six visually inspected captures](release-native-verification.json) |
| Native lifetime stress | **4 passed; 0 failed/skipped; 12.60 s**, actual xcb windows | [Additional lifetime run in the final gate](release-regression-verification.json) |
| Fresh wheel installations | Isolated core, Qt desktop and Dear PyGui installs; pip/import/launcher checks passed | [Versions, origins, scripts, wheel/log hashes and corrected harness attempt](installation-verification.json) |
| Guides | Three independently executed programs; 19 focused checks; 454 local links at publication | [Publication verification](guide-verification.json) |

The final suite freshly reran all nine native reports; it did not inherit the
EV2-097 result. Assertion groups include repeated inspector flows and two scale
variants, so 102 is not a unique-feature count. Its 100 native PNG files were
hashed, and report-declared image digests were checked. The six human-inspected
release captures are separately retained in the EV2-097 record; no claim is made
that every generated screenshot was visually inspected.

Main regression environment: **Python 3.12.3, NumPy 2.5.4, Qt/PySide6-Essentials
6.12.1, shiboken6 6.12.1, Dear PyGui 2.3.1, pygame 2.6.1, pytest 9.2.0** on Linux
x86_64/WSL2. Native tests used authenticated private X11 displays. The fresh
installed desktop smoke used cached **Qt 6.12.0**, within the declared dependency
range: five native windows, one active simulation timer, tick zero, then clean
disposal. Installed Dear PyGui rendered eight frames and disposed its context.
These smoke checks establish their stated launch/disposal scope, rather than
full real-input acceptance on every dependency version.

All **333 frozen code/configuration hashes** matched after the regression run.
The non-editable wheel contained all **97 package Python files**, byte-for-byte
equal to the checkout. Core-only imports and headless editing worked with Qt,
Dear PyGui and pygame absent. Fresh installs ran outside the checkout with
`PYTHONPATH` removed and verified the installed package origin.

The [code/guide snapshot](../../docs/artifacts/editor-v2-release100-code.tar.gz)
contains those 333 code/configuration files and three current guides, with an
internal checksum manifest. It is not a complete checkout or dependency bundle.
Use this checkout and the recorded commands for the full fixture/documentation
suite. [Handoff verification](release-handoff-verification.json) records the
archive digest, final ledger, documentation links and source identity.

## Interaction and state evidence

The [performance decision](performance-decision.md) used nine serial fresh
processes, all five windows, seed 88, 1k/3k/10k populations, two warmups, seven
samples and three repeats: **21 samples per metric/population**. Raw samples,
noise and whole-process memory are retained.

| Entities | Refresh + paint median / p95 (ms) | Native search including IPC median / p95 (ms) |
|---:|---:|---:|
| 1,000 | 71.15 / 81.99 | 190.34 / 214.56 |
| 3,000 | 128.81 / 157.03 | 398.68 / 495.64 |
| 10,000 | 348.60 / 362.70 | 1,182.54 / 1,283.89 |

**No application performance change was accepted.** Complete hierarchy
inspection and synchronous filtering remain measurable costs. Caching needs a
reliable invalidation contract for supported direct world changes; debounce
would change immediate input behavior. The earlier EV2-088 UI revision is
historical context, not a controlled performance comparison. The 10k fixture is
a stress case, not a realtime simulation promise.

All nine workers preserved supported same-version fingerprint, store order, RNG,
history, dirty state and tick. One explicit timeout reached one advance owner;
no application timer ran during measurement. **Eighteen canvas/tree image pairs**
were exactly equal before/after stable refresh. These compare current-revision
content pixels, excluding native chrome, rather than UI revisions/platforms.
Undo/Redo, Preview/Restore, file/recovery roundtrips and failure-preservation
comparisons are separately exercised by the final regression suite.

## Step completion checklist

- [x] **EV2-094:** audited repeated native-window reuse/disposal and stale drafts;
  fixed queued appearance callbacks retaining closed desktops. The initial
  [49-check audit](lifetime-verification.json) was offscreen; the final gate adds
  actual-xcb lifetime stress.
- [x] **EV2-095:** retained a [measured no-change decision](performance-decision-verification.json),
  exact image/state checks, timing noise, RSS and frozen benchmark source.
- [x] **EV2-096:** passed the [354-check failure-boundary audit](failure-boundary-verification.json),
  including all-five-window replacement guards and injected/killed-writer saves.
- [x] **EV2-097:** passed [fresh native release workflows](release-native-verification.json)
  and inspected six retained screenshots.
- [x] **EV2-098:** published and independently checked the
  [desktop guide](../../docs/desktop-guide.md), deeper implementation notes and
  explicit deferred boundaries.
- [x] **EV2-099:** passed [fresh installations](installation-verification.json),
  the [complete suite and native lifetime checks](release-regression-verification.json).
- [x] **EV2-100:** reconciled all 100 checkboxes/status pages and recorded this
  [local handoff verification](release-handoff-verification.json).

The [progress ledger](progress.md) has per-step changes and checks. Earlier
foundation, trust, workspace, authoring, inspector and system phase records
retain their original dates, sources and counts. They are history, not newly
inherited acceptance counts. The original 194-step engine/DPG roadmap remains a
separate completed record.

## Limits and unverified configurations

| Configuration | Status |
|---|---|
| Linux X11/xcb, one virtual screen, uniform DPR 1 | Observed native workflows |
| Uniform DPR 1.5 | Emulated native scale/placement/keyboard checks |
| Qt accessibility metadata and private AT-SPI export | Observed exposure; no screen-reader action/usability claim |
| Physical dual/mixed-DPI monitors and physical disconnection | **NOT RUN**; artificial offscreen-position recovery was checked |
| Screen-reader interaction, Wayland, Windows, macOS | **NOT RUN** |
| Other Python versions/platforms and dependency lower bounds | **NOT RUN** |

At maximum fonts, content requires horizontal/vertical scrolling and compact
headers/status text can truncate. Hierarchy presentation uses up to 400
materialized rows per explicit range, with a complete model; it is not seamless
virtualization. Source activation runs trusted Python. Supported registration/
component rollback does not undo arbitrary external Python effects, and the
source content check is not a cross-process file lock.

Save All leaves Python buffers separate. Recovery omits unapplied form drafts,
unsaved Python, opaque resources and arbitrary runtime policy caches. Supported
plain worlds and scene-v1 legacy-order metadata reopen; scene-v0 needs an explicit
registered migration, and future versions reject. Persisted project-prefab
migrations, general world resizing, arbitrary grid dtype/shape conversion,
generic module reconfiguration, source debugging and multiple live documents
remain outside the delivered scope. Future work needs its own scope and checks.
