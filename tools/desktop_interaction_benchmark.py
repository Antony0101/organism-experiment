#!/usr/bin/env python3
"""EV2-088 native desktop baseline; each case/repeat runs in a fresh process.

Run under the authenticated native-X11 helper, for example::

  /tmp/simworld-native-tools/run-native-x11 .venv/bin/python \
    tools/desktop_interaction_benchmark.py --output out/editor-v2/scale088-baseline \
    --archive-source

This measures inspection in Edit mode. Native timings include xdotool process
startup, X11 IPC, Qt dispatch and the observed UI effect; they are not device
latency or a realtime capacity promise. The source archive contains only an
explicit code allowlist, never display credentials or application settings.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import ceil
import os
from pathlib import Path
import resource
import shutil
from statistics import median
import subprocess
import sys
import tarfile
import tempfile
from time import perf_counter_ns, monotonic, sleep
import traceback

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CONFIGS = {
    "main_only": {"visible": ("Simulation",), "constructed": ("Simulation",)},
    "entities_only": {"visible": ("Entities",), "constructed": ("Simulation", "Entities")},
    "all_five": {"visible": ("Simulation", "Entities", "Components", "Systems", "World"),
                 "constructed": ("Simulation", "Entities", "Components", "Systems", "World")},
}
ENV_KEYS = ("QT_QPA_PLATFORM", "QT_SCALE_FACTOR", "QT_AUTO_SCREEN_SCALE_FACTOR",
            "QT_FONT_DPI", "QT_SCREEN_SCALE_FACTORS")
HELPERS = (Path("/tmp/simworld-native-tools/run-native-x11"),
           Path("/tmp/simworld-native-tools/run-x11.py"),
           Path("/tmp/simworld-native-tools/README.txt"),
           Path("/tmp/simworld-native-tools/packages.txt"),
           Path("/tmp/simworld-native-tools/Xvfb-relocation.txt"))


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--populations", type=int, nargs="+", default=[1000, 3000, 10000])
    parser.add_argument("--configs", choices=tuple(CONFIGS), nargs="+", default=list(CONFIGS))
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--samples", type=int, default=10)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--seed", type=int, default=88)
    parser.add_argument("--archive-source", action="store_true")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--population", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--config", choices=tuple(CONFIGS), help=argparse.SUPPRESS)
    parser.add_argument("--repeat", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--source-manifest", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if min(args.populations) < 2 or min(args.samples, args.repeats) < 1:
        parser.error("populations must be at least two; samples and repeats must be positive")
    if args.warmup < 0 or args.seed < 0:
        parser.error("warmup and seed must be nonnegative")
    if len(set(args.populations)) != len(args.populations) or len(set(args.configs)) != len(args.configs):
        parser.error("populations and configurations must not repeat")
    if args.worker and (args.population is None or args.population < 2 or args.config is None
                        or args.repeat is None or args.repeat < 1 or args.source_manifest is None):
        parser.error("internal worker requires a population, configuration, repeat and source manifest")
    return args


def summarize(values):
    """Retain raw values; p95 is the nearest-rank sample, without interpolation."""
    values = list(values)
    if not values:
        raise ValueError("A timing summary requires samples")
    ordered = sorted(values)
    return {"n": len(values), "median": median(values),
            "p95": ordered[ceil(.95 * len(values)) - 1], "min": ordered[0], "max": ordered[-1]}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def source_files(root=ROOT):
    """Explicit source roots only; reject symlinks rather than archiving targets."""
    paths = [root / "pyproject.toml", root / "examples/demo_water_mud.py"]
    for folder in ("simworld", "benchmarks", "tools"):
        paths.extend((root / folder).rglob("*.py"))
    paths.append(root / "tests/test_desktop_interaction_benchmark.py")
    result = {}
    for path in sorted(set(paths)):
        relative = path.relative_to(root)
        if any(part.startswith(".") or part == "__pycache__" for part in relative.parts):
            continue
        if not path.is_file():
            continue
        if path.is_symlink() or any(parent.is_symlink() for parent in path.parents if parent != root.parent):
            raise RuntimeError(f"Source archive refuses a symlink: {relative}")
        result[relative.as_posix()] = digest(path)
    return result


def validate_source(manifest, root=ROOT):
    actual = source_files(root)
    if actual != manifest["files"]:
        names = sorted(name for name in actual.keys() | manifest["files"].keys()
                       if actual.get(name) != manifest["files"].get(name))
        raise RuntimeError("Benchmark source changed: " + ", ".join(names))
    for entry in manifest["native_helpers"]:
        path = Path(entry["path"])
        if not path.is_file() or path.is_symlink() or digest(path) != entry["sha256"]:
            raise RuntimeError(f"Native helper changed: {path}")


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")


def capture_source(output, archive):
    helpers = [{"path": str(path), "sha256": digest(path)} for path in HELPERS if path.is_file()]
    manifest = {"schema_version": 1, "files": source_files(), "native_helpers": helpers}
    for key, command in (("git_head", ["git", "rev-parse", "HEAD"]),
                         ("git_source_status", ["git", "status", "--short", "--", "simworld", "benchmarks", "tools",
                                                "pyproject.toml", "examples/demo_water_mud.py",
                                                "tests/test_desktop_interaction_benchmark.py"])):
        completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        manifest[key] = completed.stdout.strip() if completed.returncode == 0 else "unavailable"
    write_json(output / "source_manifest.json", manifest)
    if archive:
        archive_path = output / "source.tar.gz"
        with tarfile.open(archive_path, "w:gz") as bundle:
            for name in manifest["files"]:
                bundle.add(ROOT / name, arcname="source/" + name, recursive=False)
            for entry in helpers:
                bundle.add(entry["path"], arcname="native_helpers/" + Path(entry["path"]).name, recursive=False)
            bundle.add(output / "source_manifest.json", arcname="source_manifest.json", recursive=False)
        manifest["archive_sha256"] = digest(archive_path)
    validate_source(manifest)
    return manifest


def memory_sample(stage):
    current = None
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            current = int(line.split()[1])
            break
    return {"stage": stage, "current_rss_kib": current,
            "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}


def worker_capacity():
    """Host RAM and container limits are context, not allocatable promises."""
    total = "unavailable"
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                total = int(line.split()[1])
                break
    except OSError:
        pass
    limits = {}
    for name in ("cpu.max", "memory.max"):
        try:
            limits[name] = (Path("/sys/fs/cgroup") / name).read_text().strip()
        except OSError:
            limits[name] = "unavailable"
    return {"host_mem_total_kib": total, "cgroup_v2_limits": limits}


def build_fixture(population, seed):
    from simworld import Appearance, Position, World
    from simworld.components import Parent
    world = World(200, 200, seed=seed)
    world.define_terrain("land", 0, color=(45, 70, 50))
    world.fill_terrain("land")
    world.define_layer("heat", default=0, min=0, max=10)
    recycled = world.spawn()
    world.despawn(recycled)
    entities = []
    for index in range(population):
        components = [Position((index * 37 % 200) + .25, (index * 73 % 200) + .25),
                      Appearance((80 + index % 160, 150, 190), 1 + index % 2)]
        if index % 20:
            components.append(Parent(entities[index - index % 20]))
        entities.append(world.spawn(*components, name=f"Bench entity {index:05d}"))
    return world, entities


def inspection_snapshot(session):
    """Expensive correctness oracle, deliberately outside every measured span."""
    from copy import deepcopy
    from simworld.editor import store_order, world_fingerprint
    return {"fingerprint": world_fingerprint(session.world), "order": store_order(session.world),
            "rng": deepcopy(session.world.rng.bit_generator.state), "tick": session.world.tick,
            "history": session.history.token, "dirty": session.dirty, "mode": session.mode}


def assert_inspection_unchanged(session, before):
    after = inspection_snapshot(session)
    if after != before:
        changed = [key for key in before if before[key] != after[key]]
        raise AssertionError("Inspection changed authored/runtime state: " + ", ".join(changed))


def tree_items(tree):
    """Walk constructed rows, including ancestor context in future hierarchy UIs."""
    stack = [tree.topLevelItem(index) for index in reversed(range(tree.topLevelItemCount()))]
    while stack:
        item = stack.pop()
        yield item
        stack.extend(item.child(index) for index in reversed(range(item.childCount())))


def exact_entity_items(tree, entity, user_role):
    return [item for item in tree_items(tree) if str(item.data(0, user_role)) == str(entity)]


def measure_worker(args):
    started_utc = datetime.now(timezone.utc).isoformat()
    started = perf_counter_ns()
    import PySide6
    from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QObject, QSettings, QTimer, Qt, qVersion
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    from benchmarks.bench import machine_info
    from simworld.editor import EditorSession
    from simworld.editor.gui_qt import DesktopApp
    from simworld.editor.gui_model import HIERARCHY_LIMIT
    import_ms = (perf_counter_ns() - started) / 1e6
    if sys.platform != "linux" or not shutil.which("xdotool"):
        raise RuntimeError("This native baseline requires Linux X11 and xdotool")
    memory = [memory_sample("after_import")]
    began = perf_counter_ns()
    world, entities = build_fixture(args.population, args.seed)
    session = EditorSession(world)
    fixture_ms = (perf_counter_ns() - began) / 1e6
    before = inspection_snapshot(session)
    memory.append(memory_sample("after_fixture"))
    with tempfile.TemporaryDirectory(prefix="simworld-scale-worker-") as temporary:
        began = perf_counter_ns()
        desktop_refresh_counts, hidden_role_refresh_counts = {}, {}
        class MeasuredDesktop(DesktopApp):
            def refresh(self, topics=()):
                for role, window in self.windows.items():
                    desktop_refresh_counts[role] = desktop_refresh_counts.get(role, 0) + 1
                    if not window.isVisible():
                        hidden_role_refresh_counts[role] = hidden_role_refresh_counts.get(role, 0) + 1
                return super().refresh(topics)
        app = MeasuredDesktop(session, settings=QSettings(str(Path(temporary) / "settings.ini"), QSettings.Format.IniFormat),
                              recovery_root=Path(temporary) / "recovery")
        if app.qt.platformName() != "xcb":
            raise RuntimeError("A real xcb platform is required; offscreen/minimal are not native evidence")
        config = CONFIGS[args.config]
        for role in config["constructed"]:
            if role != "Simulation":
                app.open_window(role)
        # Fixed sizes and deterministic overlap; each remains a native top-level
        # window. Focus/raising for a particular input is outside its timer.
        for index, (role, window) in enumerate(app.windows.items()):
            window.setGeometry(20 + index * 130, 20 + index * 35, 1000, 820)
            window.setVisible(role in config["visible"])

        def drain():
            QCoreApplication.sendPostedEvents()
            app.qt.processEvents(QEventLoop.ProcessEventsFlag.AllEvents)
            QCoreApplication.sendPostedEvents()
            app.qt.processEvents(QEventLoop.ProcessEventsFlag.AllEvents)

        drain()
        construction_ms = (perf_counter_ns() - began) / 1e6
        memory.append(memory_sample("after_construction"))
        desktop_refresh_counts.clear()
        hidden_role_refresh_counts.clear()

        class Effects(QObject):
            def __init__(self):
                super().__init__()
                self.paints = {}
            def eventFilter(self, watched, event):
                if event.type() == QEvent.Type.Paint:
                    self.paints[id(watched)] = self.paints.get(id(watched), 0) + 1
                return False

        effects = Effects()
        app.qt.installEventFilter(effects)
        refresh_counts, hidden_refresh_counts = {}, {}
        for role, window in app.windows.items():
            if role == "Simulation":
                continue
            original = window.refresh
            def counted(r=role, w=window, fn=original):
                refresh_counts[r] = refresh_counts.get(r, 0) + 1
                if not w.isVisible():
                    hidden_refresh_counts[r] = hidden_refresh_counts.get(r, 0) + 1
                return fn()
            window.refresh = counted

        advance_calls = []
        original_advance = app.controller.advance
        def advance(seconds):
            advance_calls.append(seconds)
            return original_advance(seconds)
        app.controller.advance = advance
        timers = [timer for window in app.windows.values() for timer in window.findChildren(QTimer)]
        assert timers.count(app.timer) == 1 and all(not timer.isActive() for timer in timers)
        assert len({id(window.desktop.controller) for window in app.windows.values()}) == 1
        assert all(window.desktop.session is session for window in app.windows.values())
        handles = {role: int(window.winId()) for role, window in app.windows.items()}
        assert len(set(handles.values())) == len(handles)
        assert tuple(app.windows) == config["constructed"]
        assert tuple(role for role, window in app.windows.items() if window.isVisible()) == config["visible"]

        def native(command, predicate=lambda: True, *, timeout=30):
            """Pump Qt during xdotool IPC, ending after process AND effect."""
            process = subprocess.Popen(["xdotool", *map(str, command)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            deadline = monotonic() + timeout
            try:
                while True:
                    drain()
                    done = process.poll() is not None
                    if done and process.returncode:
                        _, error = process.communicate()
                        raise AssertionError(error.decode(errors="replace"))
                    if done and predicate():
                        drain()
                        return
                    if monotonic() >= deadline:
                        raise TimeoutError("xdotool/observed UI effect exceeded 30 seconds: " + repr(command))
                    sleep(.0005)
            finally:
                if process.poll() is None:
                    process.kill()
                process.communicate()

        def focus(widget):
            window = widget.window()
            native(["windowraise", int(window.winId()), "windowfocus", int(window.winId())])
            point = widget.mapToGlobal(widget.rect().center())
            native(["mousemove", point.x(), point.y(), "click", 1], widget.hasFocus)
            drain()

        def timed(operation):
            began = perf_counter_ns()
            operation()
            return (perf_counter_ns() - began) / 1e6

        entities_window = app.windows.get("Entities")
        native_viewport = "Simulation" in config["visible"]
        native_entities = "Entities" in config["visible"]
        metrics = {name: [] for name in ("refresh_sync_ms", "refresh_pending_paint_ms", "session_select_api_ms")}
        if native_entities:
            metrics.update({name: [] for name in ("entities_search_hit_ms", "entities_search_clear_ms",
                                                  "entities_select_qt_mouse_ms", "native_entities_search_ipc_ms")})
        if native_viewport:
            metrics["native_viewport_fit_ipc_ms"] = []
        search_query = str(entities[-1])
        unfiltered_rows = None if entities_window is None else len(list(tree_items(entities_window.tree)))
        if unfiltered_rows is not None:
            assert unfiltered_rows == min(world.count(), HIERARCHY_LIMIT)
        query_rows, query_matches = None, None
        input_sequences = {"session_select_api_ms": "session.select alternating first/second full IDs; subscriber refresh included",
                           "refresh_sync_ms": "DesktopApp.refresh return; pending paints drained afterwards",
                           "refresh_pending_paint_ms": "DesktopApp.refresh plus two Qt pending-event/paint drains"}
        if native_entities:
            input_sequences.update({
                "entities_search_hit_ms": f"QLineEdit.setText({search_query!r}); synchronous search/rows callback",
                "entities_search_clear_ms": "QLineEdit.clear(); synchronous search/rows callback",
                "entities_select_qt_mouse_ms": "QtTest.mouseClick(delay=0) exact full-ID filtered row; selection subscriber refresh",
                "native_entities_search_ipc_ms": f"xdotool key --clearmodifiers ctrl+a type --clearmodifiers --delay 0 -- {search_query}; wait exact text/full-ID target row/tree paint",
            })
        if native_viewport:
            input_sequences["native_viewport_fit_ipc_ms"] = "xdotool key --clearmodifiers f; wait fitted camera and viewport paint"

        def cycle(index, retain):
            nonlocal query_rows, query_matches
            # Preparations and validation deliberately sit outside timed spans.
            if entities_window:
                entities_window.search.clear()
            session.select([])
            drain()
            results = {"refresh_sync_ms": timed(app.refresh)}
            drain()
            results["refresh_pending_paint_ms"] = timed(lambda: (app.refresh(), drain()))
            selected = entities[index % 2]
            results["session_select_api_ms"] = timed(lambda: session.select(selected))
            assert session.primary == selected
            drain()
            if native_entities:
                results["entities_search_hit_ms"] = timed(lambda: entities_window.search.setText(search_query))
                matches = exact_entity_items(entities_window.tree, entities[-1], Qt.ItemDataRole.UserRole)
                assert len(matches) == 1
                query_rows, query_matches = len(list(tree_items(entities_window.tree))), len(matches)
                drain()
                results["entities_search_clear_ms"] = timed(entities_window.search.clear)
                drain()
                entities_window.search.setText(search_query)
                session.select([])
                drain()
                item, = exact_entity_items(entities_window.tree, entities[-1], Qt.ItemDataRole.UserRole)
                parent = item.parent()
                while parent is not None:
                    parent.setExpanded(True)
                    parent = parent.parent()
                entities_window.tree.scrollToItem(item)
                drain()
                point = entities_window.tree.visualItemRect(item).center()
                results["entities_select_qt_mouse_ms"] = timed(
                    lambda: QTest.mouseClick(entities_window.tree.viewport(), Qt.MouseButton.LeftButton,
                                            Qt.KeyboardModifier.NoModifier, point, 0))
                assert session.primary == entities[-1]
                entities_window.search.clear()
                focus(entities_window.search)
                paint = effects.paints.get(id(entities_window.tree.viewport()), 0)
                results["native_entities_search_ipc_ms"] = timed(lambda: native(
                    ["key", "--clearmodifiers", "ctrl+a", "type", "--clearmodifiers", "--delay", 0, "--", search_query],
                    lambda: entities_window.search.text() == search_query
                    and bool(exact_entity_items(entities_window.tree, entities[-1], Qt.ItemDataRole.UserRole))
                    and effects.paints.get(id(entities_window.tree.viewport()), 0) > paint))
            if native_viewport:
                focus(app.viewport)
                camera = session.viewport.camera
                camera.fit(world.width, world.height)
                expected = camera.cx, camera.cy, camera.zoom
                camera.pan(30, 20)
                app.viewport.update()
                drain()
                paint = effects.paints.get(id(app.viewport), 0)
                results["native_viewport_fit_ipc_ms"] = timed(lambda: native(
                    ["key", "--clearmodifiers", "f"],
                    lambda: (camera.cx, camera.cy, camera.zoom) == expected
                    and effects.paints.get(id(app.viewport), 0) > paint))
            assert not app.last_error, app.last_error
            if retain:
                for name, value in results.items():
                    metrics[name].append(value)

        for index in range(args.warmup):
            cycle(index, False)
        memory.append(memory_sample("after_warmup"))
        for index in range(args.samples):
            cycle(index, True)
        memory.append(memory_sample("after_samples"))
        assert advance_calls == [] and all(not timer.isActive() for timer in timers)
        assert_inspection_unchanged(session, before)
        # Probe the existing callback once in Edit, without starting a timer or
        # forcing a world step. Extra windows must not multiply the advance call.
        app.timer.timeout.emit()
        assert len(advance_calls) == 1 and world.tick == before["tick"]
        assert_inspection_unchanged(session, before)
        assert all(not timer.isActive() for timer in timers)
        # Outside timing: repaint the same retained presentation twice. These
        # compare supported canvas/tree pixels within this source revision;
        # they are not a comparison with an older UI or native window chrome.
        presentation = {}
        for name, widget in (("viewport", app.viewport),
                             ("hierarchy", entities_window.tree.viewport() if entities_window else None)):
            if widget is None or not widget.isVisible():
                continue
            drain()
            first = widget.grab().toImage()
            model = entities_window.hierarchy_model if entities_window else None
            app.refresh()
            drain()
            second = widget.grab().toImage()
            assert first == second, f"Refresh changed stable {name} pixels"
            if entities_window:
                assert model == entities_window.hierarchy_model
            paths = []
            for label, captured in (("before", first), ("after", second)):
                path = args.output.with_name(args.output.stem + f"-{name}-{label}.png")
                assert captured.save(str(path))
                paths.append({"path": path.name, "sha256": digest(path)})
            presentation[name] = {"equal": True, "width": first.width(), "height": first.height(), "images": paths}
        assert_inspection_unchanged(session, before)
        screens = []
        for screen in app.qt.screens():
            rect, available = screen.geometry(), screen.availableGeometry()
            screens.append({"name": screen.name(), "geometry": rect.getRect(), "available_geometry": available.getRect(),
                            "logical_dpi": screen.logicalDotsPerInch(), "physical_dpi": screen.physicalDotsPerInch(),
                            "device_pixel_ratio": screen.devicePixelRatio()})
        hierarchy = None if entities_window is None else {
            "full_population": world.count(), "presentation_cap": HIERARCHY_LIMIT,
            "unfiltered_constructed_rows": unfiltered_rows,
            "exact_full_id_query": search_query, "query_constructed_rows": query_rows,
            "exact_id_matches": query_matches}
        xdotool_version = subprocess.run(["xdotool", "--version"], capture_output=True, text=True, check=True, timeout=5).stdout.strip()
        result = {"schema_version": 1, "result": "PASS", "population": args.population, "config": args.config,
                  "repeat": args.repeat, "seed": args.seed, "warmup": args.warmup, "samples": args.samples,
                  "started_utc": started_utc, "source_manifest_sha256": digest(args.source_manifest),
                  "construction_ms": {"runtime_imports": import_ms, "fixture": fixture_ms,
                                      "desktop_and_first_layout": construction_ms},
                  "windows": {"visible_roles": config["visible"], "constructed_roles": config["constructed"],
                              "visible_count": len(config["visible"]), "constructed_count": len(config["constructed"]),
                              "native_handles": handles, "geometry": {r: w.geometry().getRect() for r, w in app.windows.items()},
                              "desktop_refresh_counts": desktop_refresh_counts,
                              "hidden_role_refresh_counts": hidden_role_refresh_counts,
                              "auxiliary_refresh_counts": refresh_counts, "hidden_auxiliary_refresh_counts": hidden_refresh_counts},
                  "hierarchy": hierarchy, "presentation_equivalence": presentation,
                  "metrics": {name: {"unit": "ms", "raw": raw, **summarize(raw)} for name, raw in metrics.items()},
                  "not_applicable": {"native_viewport_fit_ipc_ms": "Simulation hidden"} if not native_viewport else {},
                  "input_sequences": input_sequences,
                  "invariants": {"world_fingerprint_unchanged": True, "store_order_unchanged": True, "rng_unchanged": True,
                                 "history_token_unchanged": True, "dirty_unchanged": True, "world_tick": world.tick,
                                 "shared_controllers": 1, "app_owned_simulation_timers": 1,
                                 "discovered_app_qtimers": len(timers), "active_app_qtimers": 0,
                                 "advance_calls_during_measurement": 0, "explicit_timeout_emissions": 1,
                                 "advance_calls_for_one_timeout": len(advance_calls)},
                  "environment": {"machine": machine_info(), "capacity": worker_capacity(),
                                  "PySide6": PySide6.__version__, "Qt": qVersion(),
                                  "platform": app.qt.platformName(), "screens": screens,
                                  "qt_environment": {key: os.environ.get(key) for key in ENV_KEYS},
                                  "xdotool": {"path": shutil.which("xdotool"), "version": xdotool_version,
                                              "sha256": digest(Path(shutil.which("xdotool")))},
                                  "pid": os.getpid()},
                  "memory": memory,
                  "limits": ["Authenticated virtual X11 display; no physical-device latency measurement.",
                             "Native roundtrips include xdotool process startup and IPC; focus/reset is outside timing.",
                             "Overlapping native windows are visible top levels, not simultaneous unobscured screen area.",
                             "No Wayland, mixed-DPI, physical multi-monitor, Windows or macOS coverage.",
                             "10k is an inspection stress case, not a realtime simulation promise."]}
        if not native_entities:
            result["not_applicable"].update({name: "Entities window not constructed/visible" for name in (
                "entities_search_hit_ms", "entities_search_clear_ms", "entities_select_qt_mouse_ms", "native_entities_search_ipc_ms")})
        app.qt.removeEventFilter(effects)
        app.shutdown()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        drain()
        memory.append(memory_sample("after_shutdown"))
        result["finished_utc"] = datetime.now(timezone.utc).isoformat()
        return result


def run_parent(args):
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise RuntimeError("Use an empty output directory so baseline evidence cannot be overwritten")
    source = capture_source(output, args.archive_source)
    manifest_path = output / "source_manifest.json"
    report = {"schema_version": 1, "result": "RUNNING", "started_utc": datetime.now(timezone.utc).isoformat(),
              "command": [sys.executable, *sys.argv], "source": source, "protocol": {
                  "populations": args.populations, "configs": args.configs, "repeats": args.repeats,
                  "samples_per_worker": args.samples, "warmup_cycles_per_worker": args.warmup,
                  "seed": args.seed, "execution": "serial fresh subprocess per case/repeat",
                  "p95": "nearest rank ceil(.95*N), no interpolation", "native_deadline_seconds": 30,
                  "rss_units": "KiB; Linux /proc/self/status VmRSS current and resource.ru_maxrss process peak"},
              "workers": [], "cases": []}
    try:
        for population in args.populations:
            for config in args.configs:
                case_workers = []
                for repeat in range(1, args.repeats + 1):
                    validate_source(source)
                    name = f"{population}-{config}-r{repeat}"
                    worker_output = output / (name + ".json")
                    command = [sys.executable, str(Path(__file__).resolve()), "--worker", "--output", str(worker_output),
                               "--population", str(population), "--config", config, "--repeat", str(repeat),
                               "--samples", str(args.samples), "--warmup", str(args.warmup), "--seed", str(args.seed),
                               "--source-manifest", str(manifest_path)]
                    print(f"START {name}", flush=True)
                    with (output / (name + ".log")).open("w") as log:
                        completed = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, timeout=600)
                    if completed.returncode:
                        raise RuntimeError(f"Worker {name} failed ({completed.returncode}); see {name}.log")
                    validate_source(source)
                    worker = json.loads(worker_output.read_text())
                    if worker["result"] != "PASS":
                        raise RuntimeError(f"Worker {name} did not pass")
                    case_workers.append(worker)
                    report["workers"].append({"path": worker_output.name, "sha256": digest(worker_output),
                                              "population": population, "config": config, "repeat": repeat})
                    print(f"PASS {name}", flush=True)
                keys = case_workers[0]["metrics"]
                pooled = {key: [sample for worker in case_workers for sample in worker["metrics"][key]["raw"]] for key in keys}
                report["cases"].append({"population": population, "config": config,
                                         "metrics": {key: {"unit": "ms", "raw": values, **summarize(values)} for key, values in pooled.items()},
                                         "worker_reports": [f"{population}-{config}-r{r}.json" for r in range(1, args.repeats + 1)]})
                write_json(output / "result.json", report)
        report["result"] = "PASS"
    except BaseException as error:
        report["result"] = "FAIL"
        report["error"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        report["finished_utc"] = datetime.now(timezone.utc).isoformat()
        write_json(output / "result.json", report)
    print(f"PASS {len(report['workers'])} fresh workers; retained report {output / 'result.json'}", flush=True)
    return 0


def main(argv=None):
    args = parse_args(argv)
    if not args.worker:
        return run_parent(args)
    try:
        manifest = json.loads(args.source_manifest.read_text())
        validate_source(manifest)
        result = measure_worker(args)
        validate_source(manifest)
        write_json(args.output, result)
        return 0
    except BaseException as error:
        traceback.print_exc()
        write_json(args.output, {"schema_version": 1, "result": "FAIL", "error": f"{type(error).__name__}: {error}"})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
