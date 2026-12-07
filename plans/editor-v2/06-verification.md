# G — Scale, accessibility and release

**Complete; EV2-088–100 verified.** EV2-088–EV2-100. [Roadmap and contracts](README.md).

Begin after the [previous phase](05-systems.md) passes its gate.

Within this phase, complete each change and its verification before advancing.
The final step is the phase acceptance gate.

### EV2-088 — Record multi-window interaction baselines

- [x] **Change:** Measure refresh/input/memory costs with one and five open windows at recorded 1k/3k populations and a 10k stress case.
- **Verify:** Hardware, versions, DPI, window count and input sequences are retained; extra windows never multiply simulation advances and stress capacity is not a realtime promise.

### EV2-089 — Make hierarchy traversal expandable

- [x] **Change:** Add collapsible branches, component/name filters and a visible result/total count over the full entity model.
- **Verify:** Collapsed/filtered presentation preserves stable selection and hierarchy order, including parents outside the visible result.

### EV2-090 — Window hierarchy rows

- [x] **Change:** Render a bounded visible row window with scrolling through the complete filtered model.
- **Verify:** Entities beyond the old 400-row cap are reachable; row recycling never redirects stale callbacks or references to another entity.

### EV2-091 — Complete keyboard editing workflows

- [x] **Change:** Define focus traversal and consistent escape/enter/shortcut behavior across panels, popups and tools.
- **Verify:** A keyboard user can create/open/save/select/edit/cancel without accidental world actions leaking from text fields.

### EV2-092 — Add readable theme and scale preferences

- [x] **Change:** Provide adjustable fonts, contrast-conscious states and non-color cues across all native windows.
- **Verify:** Supported per-monitor scale changes keep controls usable, preserve drafts/focus and leave simulation state unchanged.

### EV2-093 — Probe multi-monitor and accessibility boundaries

- [x] **Change:** Exercise available X11/Wayland, monitor/DPI arrangements, assistive input and screen-reader exposure of the chosen toolkit.
- **Verify:** Native-window movement/focus/placement and unavailable configurations are reported honestly; keyboard/contrast improvements are not accessibility certification.

### EV2-094 — Audit native window and callback lifetime

- [x] **Change:** Stress repeated open/close/raise, minimize/restore, project replacement and application exit with pending drafts.
- **Verify:** No duplicate callbacks/timers or retained dead windows accumulate; cancel and disconnected-display recovery preserve reachable editors and the single session.

### EV2-095 — Optimize only measured interaction costs

- [x] **Change:** Choose a demonstrated bottleneck from the new baseline and make a bounded improvement, or record a justified no-change result.
- **Verify:** Timing evidence includes noise and memory; supported image/state behavior and RNG consumption remain equal.

### EV2-096 — Audit migrations and failure boundaries

- [x] **Change:** Exercise legacy scenes/projects, recovery bundles, component migrations, system overrides/source saves and plugin reload failures across open windows.
- **Verify:** Supported old files reopen; staged model/file operations meet their documented failure contracts and stale drafts cannot modify replacement data.

### EV2-097 — Run real-input desktop release workflows

- [x] **Change:** Drive entity/type/system/world editing, files, recovery and viewport tools across independent native windows and inspect screenshots.
- **Verify:** Each claimed workflow has observed native-window outcomes; failed checks block acceptance and unavailable monitor/platform paths retain NOT RUN status.

### EV2-098 — Publish the revised desktop guides

- [x] **Change:** Document each window, type-versus-instance editing, source Save/Reload, shared Undo, Preview/Restore, drafts and recovery.
- **Verify:** Examples run independently; launch instructions name the delivered frontend and proposed/deferred tools are clearly separated from implemented behavior.

### EV2-099 — Run installation and regression gates

- [x] **Change:** Verify fresh core/desktop installs, retained DPG launch compatibility, full suite, command roundtrips and optional GUI import boundaries.
- **Verify:** Record actual versions/counts/skips; same-version state/RNG/order comparisons pass and native window/timer subscriptions stay bounded.

### EV2-100 — Record the v2 release handoff

- [x] **Change:** Write a local evidence-linked checklist with delivered scope, timings, state/image comparisons, known limits and unverified paths.
- **Verify:** Every completed EV2 step is backed by its checks; no count/platform result is inherited and deferred design decisions remain visible.

