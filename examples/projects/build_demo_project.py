"""Regenerate the documented editor project using headless editing APIs.

Only the named demo outputs are replaced; unrelated files are left in place.
Run from the repository: python examples/projects/build_demo_project.py
"""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse

from simworld import worldgen
from simworld.editor import (EditorSession, ComponentSchema, FieldSchema, DefineLayer, DefinePrefab)
from simworld.editor.project import ProjectManager, is_project
from simworld.editor.scenes import new_world, RecentFiles, save_scene


def build_demo_project(folder=None):
    root = (Path(__file__).with_name("demo_project") if folder is None else Path(folder)).resolve()
    project = ProjectManager.open(root) if is_project(root) else ProjectManager.create(root, name="Demo project")
    with TemporaryDirectory(prefix="simworld-demo-") as temporary:
        # Build the replacement scene in a detached session. Existing project
        # templates belong to the old demo until the named outputs below are
        # regenerated; this is construction, rather than an interactive type
        # migration of that project's persisted usages.
        session = EditorSession(new_world(96, 64, seed=7),
                                recent=RecentFiles(Path(temporary) / "recent.json"))
        session.schemas.define(ComponentSchema(
            "Territory", [
                FieldSchema("radius", "float", 6., min=0., max=50., tooltip="how far this organism defends"),
                FieldSchema("home", "vec2", (0., 0.), tooltip="the spot it returns to"),
                FieldSchema("stance", "choice", "calm", choices=["calm", "wary", "aggressive"]),
                FieldSchema("tint", "color", (200, 120, 60)),
            ], category="ecology", doc="Where an organism lives and how it defends it."))
        session.project = project
        source = Path(__file__).resolve().parents[1] / "plugin_toxin" / "toxin.py"
        target = project.plugins_dir / "toxin.py"
        text = source.read_text(encoding="utf-8")
        if not target.exists():
            project.new_plugin_file("toxin", text)
        elif target.read_text(encoding="utf-8") != text:
            target.write_text(text, encoding="utf-8")
        project.load_plugins(session.world)
        session.define_terrain("water", 1, 4., color=(35, 85, 170), fertility=0.)
        session.define_terrain("mud", 2, 2.5, color=(120, 90, 55), fertility=1.4)
        session.define_terrain("rock", 3, passable=False, color=(110, 110, 120), fertility=0.)
        # Procedural initial terrain/field data uses the engine's seeded helpers.
        worldgen.terrain_from_noise(session.world, [("water", .25), ("mud", .45), ("land", .93), ("rock", 1.)], scale=24)
        session.execute(DefineLayer("nutrients", default=.6, kind="field", min=0., max=3., regrow=.008,
                                    regrow_by="fertility", diffusion=.04, diffuse_on=["mud", "land"],
                                    color=(60, 255, 90), tooltip="food: regrows on mud/land, spreads slowly"))
        session.world.layers["nutrients"].data *= session.world.terrains.mask(["mud", "land"])
        forager = {
            "Position": {}, "Energy": {"value": 40., "max": 100.},
            "Metabolism": {"basal": .3, "diet": {"nutrients": 3.}}, "Mover": {"speed": 1.2},
            "Brain": {"kind": "seek_field", "params": {"field": "nutrients", "radius": 3, "bite": 1.}},
            "Reproduction": {"threshold": 60., "cost": 5., "offspring_energy": 25., "cooldown": 15., "mutation_rate": .08},
            "Genome": {"genes": {"Mover.speed": 1.2, "Metabolism.basal": .3}},
            "Age": {"lifespan": 250.}, "Appearance": {"color": [255, 240, 120], "size": 1}, "Territory": {},
        }
        sensitive = deepcopy(forager)
        sensitive["Toxin"] = {"damage_per_unit": 3.}
        sensitive["Appearance"]["color"] = [245, 120, 190]
        scout = {"Position": {}, "Energy": {"value": 40., "max": 100.}, "Mover": {"speed": 2.},
                 "Metabolism": {"basal": .2, "diet": {"nutrients": 3.}},
                 "Brain": {"kind": "random_walk"}, "Appearance": {"color": [100, 200, 250], "size": 1}}
        for name, spec in (("forager", forager), ("scout", scout), ("sensitive_forager", sensitive)):
            session.execute(DefinePrefab(name, spec))
            session.save_prefab_to_project(name)
        positions = worldgen.random_positions(session.world, 62)
        for index, position in enumerate(positions):
            prefab = "forager" if index < 50 else "sensitive_forager" if index < 55 else "scout"
            session.spawn_prefab(prefab, position=position, name=f"{prefab} {index + 1}", select=False)
        session.clear_selection()
        session.set_active_terrain("rock")
        session.brush.radius = 1.2
        session.viewport.camera.fit(96, 64)
        # Save only owned schema/scene outputs: SchemaStore.save_dir deliberately
        # prunes removed schemas, which is inappropriate for a demo regeneration.
        (project.schemas_dir / "Territory.json").write_text(session.schemas.schemas["Territory"].to_json() + "\n", encoding="utf-8")
        save_scene(session.world, project.scene_path("main"), session.schemas, name="main", editor=session.editor_meta())
        project.meta.update(name="Demo project", main_scene="scenes/main.scene.json")
        project.save_meta()
    return root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=None, help="Project folder (default: adjacent demo_project)")
    args = parser.parse_args()
    print(build_demo_project(args.out))


if __name__ == "__main__":
    main()
