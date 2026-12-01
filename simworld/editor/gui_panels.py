"""Dear PyGui views of the detached editor models; model commands own edits."""

import dearpygui.dearpygui as dpg

from .gui_model import dpg_color_to_rgb, format_value, parse_text_value
from .inspector import entity_choices, inspect_entity, world_panel, prefab_panel
from .commands_world import DefineLayer
from .schema import ComponentSchema, FieldSchema, FIELD_TYPES
from .session import EDIT

__all__ = ["InspectorView"]
__all__ += ["WorldView", "PrefabView"]
__all__ += ["SchemaDialog"]


def _busy(tag):
    state = dpg.get_item_state(tag)
    return state.get("active", False) or state.get("focused", False)


class InspectorView:
    """Keep field item identities stable while synchronizing detached values."""

    def __init__(self, app, parent="insp_body"):
        self.app, self.parent = app, parent
        self.widgets = {}
        self._signature = None
        self._fields = {}
        self._choices = {}
        self._editable = []

    def _commit(self, key, value):
        field = self._fields[key]
        kind = field.kind
        if kind in ("choice", "entity") and key in self._choices:
            value = self._choices[key][value]
        elif kind == "entity" or kind == "int" and isinstance(value, str):
            value = int(value)
        elif kind == "color":
            value = dpg_color_to_rgb(value)
        elif kind == "vec2":
            value = tuple(value[:2])
        elif kind in ("tuple", "list", "json"):
            value = parse_text_value(kind, value)
        session = self.app.session
        if field.component == "Parent" and field.name == "entity":
            session.reparent_entity(field.entity, value or None)
        else:
            session.run(field.make_command(value, clamp=field.min is not None or field.max is not None))

    def _field(self, field, parent):
        key = field.component, field.name
        tag = f"insp_field_{field.component}_{field.name}"
        self.widgets[key] = tag
        callback = self.app.cbv(lambda value, key=key: self._commit(key, value))
        kw = dict(label=field.label, tag=tag, parent=parent, width=170, callback=callback)
        kind = field.kind
        if kind == "readonly":
            dpg.add_text(tag=tag, parent=parent)
        elif kind == "float":
            dpg.add_input_double(**kw, step=0, format="%.6g")
        elif kind == "int" and -(2**31) <= field.value < 2**31:
            dpg.add_input_int(**kw, step=0)
        elif kind == "bool":
            dpg.add_checkbox(**{k: v for k, v in kw.items() if k != "width"})
        elif kind == "color":
            dpg.add_color_edit(**kw, no_alpha=True, default_value=(*field.value[:3], 255))
        elif kind == "vec2":
            dpg.add_input_doublex(**kw, size=2, format="%.6g")
        elif kind == "choice" or kind == "entity" and len(self.app.session.world.entities()) <= 600:
            dpg.add_combo([], **kw)
        else:
            # DPG input_int is signed 32-bit. Text preserves full generational IDs.
            dpg.add_input_text(**kw, on_enter=kind != "text")
        if not field.readonly:
            self._editable.append(tag)
        if field.tooltip:
            with dpg.tooltip(tag):
                dpg.add_text(field.tooltip, wrap=280)

    def refresh(self):
        session = self.app.session
        entity = session.primary
        if entity is None:
            if self._signature != (id(session.world), None):
                dpg.delete_item(self.parent, children_only=True)
                dpg.add_text("Select an entity to inspect.", parent=self.parent)
                self.widgets.clear()
                self._signature = (id(session.world), None)
            return
        model = inspect_entity(session.world, entity)
        fields = {(f.component, f.name): f for panel in model.components for f in panel.fields}
        signature = (id(session.world), entity, len(session.world.entities()) > 600,
                     tuple((p.name, tuple((f.name, f.type, f.kind, f.tooltip, f.kind == "int" and not -(2**31) <= f.value < 2**31)
                                          for f in p.fields)) for p in model.components))
        self._fields = fields
        if signature != self._signature:
            dpg.delete_item(self.parent, children_only=True)
            self.widgets.clear(); self._choices.clear(); self._editable.clear()
            dpg.add_text("", tag="insp_heading", parent=self.parent, wrap=290)
            dpg.add_button(label="Rename...", parent=self.parent, callback=self.app.act(self.app.cmd_rename))
            dpg.add_combo([], label="Parent", tag="insp_parent", parent=self.parent, width=170,
                          callback=self.app.cbv(self._parent))
            self._editable.append("insp_parent")
            with dpg.group(horizontal=True, parent=self.parent):
                dpg.add_combo([], tag="insp_add_component", width=170)
                dpg.add_button(label="Add", tag="insp_add", callback=self.app.act(self._add))
            self._editable.extend(("insp_add_component", "insp_add"))
            for panel in model.components:
                with dpg.collapsing_header(label=panel.name, default_open=True, parent=self.parent) as group:
                    tag = "insp_remove_" + panel.name
                    dpg.add_button(label="Remove", tag=tag,
                        callback=self.app.act(lambda name=panel.name: session.remove_component(entity, name)))
                    self._editable.append(tag)
                    for field in panel.fields:
                        self._field(field, group)
            self._signature = signature
        self.set_enabled()
        dpg.set_value("insp_heading", f"{model.label}  (id {entity})")
        choices = entity_choices(session.world, exclude=entity)
        if not _busy("insp_parent"):
            self._parents = {label: value for value, label in choices}
            dpg.configure_item("insp_parent", items=list(self._parents))
            dpg.set_value("insp_parent", next((label for label, value in self._parents.items() if value == model.parent), "(none)"))
        else:
            self.app.flags.mark("inspector")
        if not _busy("insp_add_component"):
            current = dpg.get_value("insp_add_component")
            dpg.configure_item("insp_add_component", items=model.addable)
            dpg.set_value("insp_add_component", current if current in model.addable else next(iter(model.addable), ""))
        else:
            self.app.flags.mark("inspector")
        for key, field in fields.items():
            tag = self.widgets[key]
            if _busy(tag):
                self.app.flags.mark("inspector")
                continue
            value = field.value
            if field.kind == "choice" or field.kind == "entity" and len(session.world.entities()) <= 600:
                pairs = field.choices if field.kind == "entity" else [(v, str(v)) for v in field.choices]
                labels = [label for _, label in pairs]
                pairs = [(v, f"{label} ({index + 1})" if labels.count(label) > 1 else label)
                         for index, (v, label) in enumerate(pairs)]
                mapping = {label: v for v, label in pairs}
                self._choices[key] = mapping
                dpg.configure_item(tag, items=list(mapping))
                value = next((label for label, v in mapping.items() if v == value), str(value))
            elif field.kind in ("tuple", "list", "json"):
                value = format_value(field.kind, value)
            elif field.readonly:
                value = field.label + ": " + str(value)
            elif field.kind == "entity" or field.kind == "int" and not -(2**31) <= value < 2**31:
                value = str(value)
            elif field.kind == "color":
                value = (*value[:3], 255)
            dpg.set_value(tag, value)

    def _parent(self, label):
        self.app.session.reparent_entity(self.app.session.primary, self._parents[label] or None)

    def _add(self):
        self.app.session.add_component(self.app.session.primary, dpg.get_value("insp_add_component"))

    def set_enabled(self):
        for tag in self._editable:
            if dpg.does_item_exist(tag):
                dpg.configure_item(tag, enabled=self.app.session.mode == EDIT)


class WorldView:
    """Render world rows and commit their model-produced commands."""

    def __init__(self, app, parent="world_body"):
        self.app, self.parent = app, parent
        self.widgets, self._controls = {}, {}
        self._signature = None
        self.system_order = []

    def _commit(self, key, raw):
        label, kind, value, commit, readonly = self._controls[key]
        if readonly:
            return
        if kind == "json":
            raw = parse_text_value("json", raw)
        elif kind == "optional":
            raw = None if raw.strip().lower() in ("", "none", "null") else float(raw)
        elif kind == "int":
            raw = int(raw)
        elif kind == "color":
            raw = dpg_color_to_rgb(raw)
        commit(raw)

    def refresh(self):
        session = self.app.session
        model = world_panel(session.world, session.viewport.settings)
        controls = {}
        def add(section, name, attr, value, fn, kind=None, readonly=False):
            kind = kind or ("bool" if isinstance(value, bool) else "float" if isinstance(value, float)
                            else "int" if isinstance(value, int) else "text" if isinstance(value, str) else "json")
            controls[(section, name, attr)] = (f"{name}: {attr}", kind, value, fn, readonly)
        for row in model.layers:
            add("Layers", row.name, "description", f"{row.kind}, {row.dtype}, shape={row.shape}", None, readonly=True)
            add("Layers", row.name, "visible", row.visible,
                lambda v, name=row.name: self.app._set_overlay(layer=name, visible=v),
                readonly=not self.app._numeric_layer(row.name))
            for attr in ("min", "max", "decay", "diffusion", "tooltip", "color"):
                add("Layers", row.name, attr, getattr(row, attr),
                    lambda v, row=row, attr=attr: session.execute(row.property_command(attr, v)),
                    kind="optional" if attr in ("min", "max") else "json" if attr == "color" else None)
            for key, value in row.props.items():
                add("Layers", row.name, "props." + key, value,
                    lambda v, row=row, key=key: session.execute(row.property_command("props." + key, v)), kind="json")
        for row in model.terrains:
            add("Terrain", row.name, "id", row.id, None, readonly=True)
            for attr in ("move_cost", "passable", "color", "props"):
                add("Terrain", row.name, attr, getattr(row, attr),
                    lambda v, row=row, attr=attr: session.execute(row.edit_command(**{attr: v})),
                    kind="color" if attr == "color" else "json" if attr == "props" else None)
        for row in model.settings:
            add("Settings", row.name, "value", row.value,
                lambda v, row=row: session.execute(row.make_command(v)), readonly=row.readonly)
        for row in model.resources:
            add("Resources", row.key, "value", row.value,
                lambda v, row=row: session.execute(row.make_command(v)), kind="json", readonly=row.readonly)
        for row in model.modules:
            add("Modules", row.name, "enabled", row.enabled,
                lambda v, row=row: session.execute(row.toggle_command(v)))
            add("Modules", row.name, "description", f"{row.description} | options={row.options}", None, readonly=True)
        self.system_order = [row.name for row in model.systems]
        for row in model.systems:
            add("Systems", row.name, "enabled", row.enabled,
                lambda v, row=row: session.execute(row.toggle_command(v)))
            add("Systems", row.name, "order", row.order,
                lambda v, row=row: session.execute(row.order_command(v)), kind="float")
            add("Systems", row.name, "description",
                f"#{row.position} {row.stage}, every {row.every}, module={row.module}\n"
                f"reads={row.reads} writes={row.writes}\n{row.doc}", None, readonly=True)
        self._controls = controls
        signature = (id(session.world), tuple(sorted((key, spec[1], spec[4]) for key, spec in controls.items())))
        if signature != self._signature:
            dpg.delete_item(self.parent, children_only=True)
            self.widgets.clear()
            dpg.add_text("", tag="world_summary", parent=self.parent)
            with dpg.group(horizontal=True, parent=self.parent):
                dpg.add_button(label="New layer...", tag="world_new_layer", callback=self.app.act(lambda: self._definition("layer")))
                dpg.add_button(label="New terrain...", tag="world_new_terrain", callback=self.app.act(lambda: self._definition("terrain")))
            dpg.add_text("", tag="world_execution_order", parent=self.parent, wrap=295)
            groups = {}
            for index, (key, (label, kind, value, fn, readonly)) in enumerate(controls.items()):
                section = key[0]
                if section not in groups:
                    groups[section] = dpg.add_collapsing_header(label=section, parent=self.parent, default_open=False)
                tag = self.widgets[key] = f"world_control_{index}"
                kw = dict(tag=tag, parent=groups[section], label=label,
                          callback=self.app.cbv(lambda value, key=key: self._commit(key, value)))
                if readonly:
                    dpg.add_text(tag=tag, parent=groups[section], wrap=290)
                elif kind == "bool":
                    dpg.add_checkbox(**kw)
                elif kind == "float":
                    dpg.add_input_double(**kw, width=145, step=0, format="%.6g")
                elif kind == "color":
                    dpg.add_color_edit(**kw, width=145, no_alpha=True, default_value=(*value[:3], 255))
                else:
                    dpg.add_input_text(**kw, width=145, on_enter=True)
            self._signature = signature
            self._groups = groups
        for section, group in self._groups.items():
            dpg.reorder_items(group, 1, [dpg.get_alias_id(self.widgets[key]) for key in controls if key[0] == section])
        dpg.set_value("world_summary", f"{model.width} × {model.height} | tick {model.tick}")
        dpg.set_value("world_execution_order", "Execution order: " + " → ".join(self.system_order))
        for key, (label, kind, value, fn, readonly) in controls.items():
            tag = self.widgets[key]
            if _busy(tag):
                self.app.flags.mark("world")
                continue
            if readonly:
                value = f"{label}: {value}"
            elif kind == "json":
                value = format_value("json", value)
            elif kind in ("int", "optional"):
                value = "" if value is None else str(value)
            elif kind == "color":
                value = (*value[:3], 255)
            dpg.set_value(tag, value)
        self.set_enabled()

    def set_enabled(self):
        for key, tag in self.widgets.items():
            if not self._controls[key][4]:
                # Overlay visibility is a view preference, editable during play.
                dpg.configure_item(tag, enabled=self.app.session.mode == EDIT or key[2] == "visible")
        for tag in ("world_new_layer", "world_new_terrain"):
            if dpg.does_item_exist(tag):
                dpg.configure_item(tag, enabled=self.app.session.mode == EDIT)

    def _definition(self, kind):
        if dpg.does_item_exist("world_define_dialog"):
            dpg.delete_item("world_define_dialog")
        template = ('{"name":"signal", "dtype":"float64", "default":0}' if kind == "layer"
                    else '{"name":"new_terrain", "id":' + str(max(self.app.session.world.terrains.by_id, default=-1) + 1) + '}')
        with dpg.window(label="New " + kind, tag="world_define_dialog", modal=True, width=500, pos=(300, 150)):
            dpg.add_text("Enter a JSON object describing this " + kind + ".")
            dpg.add_input_text(tag="world_definition", default_value=template, multiline=True, width=-1, height=120)
            dpg.add_button(label="Apply", tag="world_define_apply", callback=self.app.act(lambda: self._apply_definition(kind)))
            dpg.add_button(label="Cancel", callback=self.app.act(lambda: dpg.delete_item("world_define_dialog")))

    def _apply_definition(self, kind):
        values = parse_text_value("json", dpg.get_value("world_definition"))
        session = self.app.session
        if kind == "layer":
            session.execute(DefineLayer(**values))
        else:
            session.define_terrain(**values)
        dpg.delete_item("world_define_dialog")


class PrefabView:
    def __init__(self, app, parent="prefab_body"):
        self.app, self.parent = app, parent
        self._built = False

    def _choose(self, name):
        self.app.session.active_prefab = name
        self.app.session.set_tool("spawn")

    def refresh(self):
        session = self.app.session
        if not self._built:
            dpg.add_combo([], tag="prefab_choice", parent=self.parent, width=180, callback=self.app.cbv(self._choose))
            for label, tag, fn in (("Spawn at view center", "prefab_spawn", lambda: session.spawn_prefab(dpg.get_value("prefab_choice"))),
                                   ("Use spawn tool", "prefab_tool", lambda: self._choose(dpg.get_value("prefab_choice"))),
                                   ("Delete prefab", "prefab_delete", lambda: session.delete_prefab(dpg.get_value("prefab_choice"))),
                                   ("Save to project", "prefab_save", lambda: session.save_prefab_to_project(dpg.get_value("prefab_choice")))):
                dpg.add_button(label=label, tag=tag, parent=self.parent, callback=self.app.act(fn))
            dpg.add_input_text(tag="prefab_capture_name", hint="Prefab name", parent=self.parent, width=180)
            dpg.add_button(label="Capture selected entity", tag="prefab_capture", parent=self.parent,
                           callback=self.app.act(lambda: session.define_prefab_from_selection(dpg.get_value("prefab_capture_name"))))
            dpg.add_text("", tag="prefab_description", parent=self.parent, wrap=295)
            self._built = True
        rows = prefab_panel(session.world, session.project.prefab_names() if session.project else ())
        names = [row.name for row in rows]
        if not _busy("prefab_choice"):
            current = session.active_prefab
            current = current if current in names else next(iter(names), "")
            session.active_prefab = current or None
            dpg.configure_item("prefab_choice", items=names)
            dpg.set_value("prefab_choice", current)
        else:
            self.app.flags.mark("prefabs")
        dpg.set_value("prefab_description", "\n".join(f"{r.name}: {', '.join(r.components)}" + (" [project]" if r.in_project else "") for r in rows))
        self.set_enabled()

    def set_enabled(self):
        if not self._built:
            return
        session = self.app.session
        valid = dpg.get_value("prefab_choice") in session.world.prefabs
        dpg.configure_item("prefab_tool", enabled=valid)
        for tag in ("prefab_spawn", "prefab_delete", "prefab_save"):
            dpg.configure_item(tag, enabled=session.mode == EDIT and valid and (tag != "prefab_save" or session.project is not None))
        dpg.configure_item("prefab_capture", enabled=session.mode == EDIT and session.primary is not None)


class SchemaDialog:
    """Edit data-only schema rows; registration and migration stay in session."""

    def __init__(self, app):
        self.app = app
        self.rows = []
        self._serial = 0
        self._existing = None

    @staticmethod
    def _default_text(field):
        if field.type in ("str", "choice"):
            return field.default
        return format_value(field.type if field.type in ("vec2", "color") else "json", field.default)

    def show(self, name=None):
        name = None if name == "(new)" else name
        schema = self.app.session.schemas.schemas.get(name) if name is not None else None
        self._existing = name
        self.rows = []
        self._serial = 0
        with self.app._modal("Component schema", tag="schema_dialog", width=min(760, self.app.width - 40)):
            dpg.add_combo(["(new)", *sorted(self.app.session.schemas.schemas)], label="Existing schema",
                          tag="schema_existing", default_value=name or "(new)", width=200,
                          callback=self.app.cbv(self.show))
            dpg.add_input_text(label="Component name", tag="schema_name", default_value=schema.name if schema else "",
                               enabled=schema is None, width=220)
            dpg.add_input_text(label="Category", tag="schema_category", default_value=schema.category if schema else "user", width=220)
            dpg.add_input_text(label="Description", tag="schema_doc", default_value=schema.doc if schema else "", width=500)
            dpg.add_text("Defaults: text for strings/choices, numbers/true/false, or comma-separated vectors.", wrap=700)
            dpg.add_group(tag="schema_rows")
            dpg.add_button(label="Add field", tag="schema_add_field", callback=self.app.act(self.add_row))
            dpg.add_text("", tag="schema_error", color=(255, 100, 100), wrap=700)
            with dpg.group(horizontal=True):
                dpg.add_button(label="Apply", tag="schema_apply", callback=self.app.act(self.apply))
                dpg.add_button(label="Delete schema", tag="schema_delete", callback=self.app.act(self.delete))
                dpg.add_button(label="Cancel", tag="schema_cancel", callback=self.app.act(lambda: dpg.delete_item("schema_dialog")))
        for field in schema.fields if schema else [FieldSchema("value")]:
            self.add_row(field)
        dpg.configure_item("schema_dialog", height=max(320, min(620, self.app.height - 150)))
        self.set_enabled()

    def add_row(self, field=None):
        field = FieldSchema(f"field{self._serial + 1}") if field is None else field
        row = self._serial
        self._serial += 1
        self.rows.append(row)
        prefix = f"schema_field_{row}_"
        with dpg.group(tag=prefix + "group", parent="schema_rows"):
            with dpg.group(horizontal=True):
                dpg.add_input_text(hint="Field name", tag=prefix + "name", default_value=field.name, width=120)
                dpg.add_combo(FIELD_TYPES, tag=prefix + "type", default_value=field.type, width=90,
                              callback=self.app.cbv(lambda kind, row=row: self._change_type(row, kind)))
                dpg.add_input_text(label="Default", tag=prefix + "default", default_value=self._default_text(field), width=180)
                dpg.add_button(label="Remove", callback=self.app.act(lambda row=row: self.remove_row(row)))
            with dpg.group(horizontal=True):
                dpg.add_input_text(label="Min", tag=prefix + "min", default_value="" if field.min is None else str(field.min), width=65,
                                   enabled=field.type in ("float", "int"))
                dpg.add_input_text(label="Max", tag=prefix + "max", default_value="" if field.max is None else str(field.max), width=65,
                                   enabled=field.type in ("float", "int"))
                dpg.add_input_text(label="Choices (JSON)", tag=prefix + "choices", default_value=format_value("json", field.choices), width=190,
                                   enabled=field.type == "choice")
            dpg.add_input_text(label="Tooltip", tag=prefix + "tooltip", default_value=field.tooltip, width=500)
            dpg.add_separator()

    def remove_row(self, row):
        self.rows.remove(row)
        dpg.delete_item(f"schema_field_{row}_group")

    def _change_type(self, row, kind):
        prefix = f"schema_field_{row}_"
        dpg.set_value(prefix + "type", kind)
        default = FieldSchema("value", type=kind, choices=["a", "b"] if kind == "choice" else [])
        dpg.set_value(prefix + "default", self._default_text(default))
        dpg.set_value(prefix + "choices", format_value("json", default.choices))
        dpg.configure_item(prefix + "choices", enabled=kind == "choice")
        for key in ("min", "max"):
            dpg.set_value(prefix + key, "")
            dpg.configure_item(prefix + key, enabled=kind in ("float", "int"))

    def _read(self):
        fields = []
        for row in self.rows:
            prefix = f"schema_field_{row}_"
            get = lambda key: dpg.get_value(prefix + key)
            kind, text = get("type"), get("default")
            default = (text if kind in ("str", "choice") else None if not text.strip()
                       else parse_text_value(kind if kind in ("vec2", "color") else "json", text))
            fields.append(FieldSchema(get("name"), type=kind, default=default,
                min=float(get("min")) if get("min").strip() else None,
                max=float(get("max")) if get("max").strip() else None,
                tooltip=get("tooltip"), choices=parse_text_value("list", get("choices")) if kind == "choice" else []))
        return ComponentSchema(dpg.get_value("schema_name"), fields=fields,
                               category=dpg.get_value("schema_category"), doc=dpg.get_value("schema_doc"))

    def apply(self):
        try:
            self.app.session.define_schema(self._read())
        except Exception as exc:
            dpg.set_value("schema_error", str(exc))
            raise
        dpg.delete_item("schema_dialog")

    def delete(self):
        try:
            self.app.session.remove_schema(self._existing)
        except Exception as exc:
            dpg.set_value("schema_error", str(exc))
            raise
        dpg.delete_item("schema_dialog")

    def set_enabled(self):
        if dpg.does_item_exist("schema_dialog"):
            editing = self.app.session.mode == EDIT
            dpg.configure_item("schema_apply", enabled=editing)
            dpg.configure_item("schema_delete", enabled=editing and self._existing in self.app.session.schemas.schemas)
