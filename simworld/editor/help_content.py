"""Plain-language editor help, importable without any GUI dependency."""
import json


FORMATS = {
    'float': 'Enter a finite number, for example 1.0, 0.25 or -2.5. NaN and infinity are not accepted.',
    'int': 'Enter a whole number, for example 0, 3 or 20. Decimal text such as 1.5 is not accepted.',
    'bool': 'Enter true or false without quotes; capitalization does not matter.',
    'text': 'Enter ordinary text without JSON quotes.',
    'color': 'Enter three RGB channels from 0 to 255, for example [255, 128, 0]. Alpha and hex color strings are not accepted here.',
    'vec2': 'Enter two finite numbers, for example [2.5, 3.0].',
    'tuple': 'Enter a numeric sequence, for example [1, 2]. Keep the required number of items.',
    'entity': 'Enter a full live entity ID as a whole number, or 0 for no target. Use Choose target to avoid typing an ID.',
    'choice': 'Choose one of the listed values. Text choices may be entered without quotes.',
    'list': 'Enter a JSON array, for example [1, 2, 3]. Use double quotes for text items: ["food", "heat"].',
    'json': 'Enter JSON data: 1.5, true, null, [1, 2], or {"amount": 5}. Object keys and text values need double quotes; Python None is written null.',
    'readonly': 'This value is shown for inspection and cannot be edited here.',
}

WORLD_SETTINGS = {
    'width': 'Number of grid cells from left to right. Fixed for this world; choose dimensions when creating a new world.',
    'height': 'Number of grid cells from top to bottom. Fixed for this world; choose dimensions when creating a new world.',
    'seed': 'Reset the random-number generator used by future simulation choices. Enter a nonnegative whole number, such as 0 or 42. This does not regenerate existing terrain or entities.',
    'dt': 'Simulation time advanced per successful tick. Enter a number greater than 0, such as 1.0 or 0.1. This is simulated time, not the display refresh rate.',
    'cell_size': 'Size of the spatial-hash buckets used to find nearby entities. Enter a number greater than 0, such as 8.0. This does not change grid dimensions, cell drawing size or camera zoom.',
    'energy_component': 'Registered component name used by energy-related behavior, for example Energy. This selects the data component; it is not an energy amount.',
    'default_speed': 'Fallback movement speed when an entity has no Mover.speed. Enter a finite number at least 0, in world units per simulated time unit.',
    'shuffle_actions': 'When true, queued actions are processed in random order using the world RNG. This does not change the system schedule.',
}

RESOURCES = {
    'dt': 'Read-only runtime copy of the time step. Change the dt setting above to update it.',
    'time': 'Read-only elapsed simulated time. The engine advances it after successful ticks.',
    'tick': 'Read-only number of completed simulation ticks.',
    'rng': 'The runtime random-number generator, used for reproducible random choices. Generator(PCG64) identifies its algorithm; the memory address is diagnostic text, not an input value. Use seed to reset it.',
    'settings': 'Read-only runtime reference to the world settings. Edit individual setting rows instead of this object description.',
    'reproduction_pending': 'Number of offspring currently queued by the reproduction module. It helps enforce the population limit and is reset by reproduction processing; this is not the desired population size.',
}

LAYER_FIELDS = {
    'min': 'Lower bound used by layer edits. Enter a finite number or JSON null for no lower limit. It must not exceed max.',
    'max': 'Upper bound used by layer edits. Enter a finite number or JSON null for no upper limit. It must not be below min.',
    'decay': 'Rate at which a floating-point field fades over simulated time. Enter a number at least 0; 0 disables decay. The resources update system, or an explicit layer decay call, applies this rate.',
    'diffusion': 'Rate at which a floating-point field spreads into neighboring cells. Enter a number at least 0; 0 disables diffusion. The resources update system, or an explicit diffusion call, applies this rate.',
    'tooltip': 'A short description of what this layer represents, for example Heat available to organisms. Enter ordinary text.',
    'color': 'Optional RGB color metadata for the layer. Enter [255, 80, 0] or null to leave it unspecified. This does not repaint terrain or entity colors.',
}

LAYER_PROPS = {
    'regrow': 'Fractional regrowth rate toward this field’s max, applied by the resources system over dt. Use a finite number such as 0.05; 0 disables regrowth. A nonzero rate requires max.',
    'regrow_by': 'Optional terrain property used to multiply regrowth, for example the JSON string "fertility". That property must exist on a terrain definition. null removes the terrain multiplier.',
    'diffuse_on': 'Optional list of terrain names allowed by field diffusion, for example ["land", "water"]. null allows all terrain. This affects the resources system’s diffusion mask, not pathfinding.',
}

TERRAIN_FIELDS = {
    'id': 'Read-only integer stored in terrain grid cells to identify this terrain type. Choose a terrain name in the painting palette instead of changing this ID.',
    'move_cost': 'Cost used by terrain-aware movement and pathfinding. Passable terrain requires a finite number greater than 0; larger values make traversal more expensive. Blocked terrain still requires a finite cost.',
    'passable': 'Whether entities may enter cells of this terrain using terrain-aware movement/pathfinding. Enter true or false.',
    'color': 'Terrain display color. Enter exactly three RGB channels in [0, 255], for example [80, 140, 60].',
    'props': 'Extra terrain properties as a JSON object, for example {"fertility": 1.5}. Apply merges these keys with existing properties; omitted keys are retained.',
}

SYSTEM_FIELDS = {
    'enabled': 'Allow this system to run when its stage, module and frequency gates also allow it. Enter true or false. Enabling it does not run it immediately.',
    'order': 'Numeric execution order within this system’s stage. Lower numbers run first; ties use registration order. Negative and decimal orders are allowed.',
    'stage': 'An existing scheduler stage. Select an available stage; this control does not create a new stage. Stages run before numeric order is considered.',
    'every': 'Frequency in simulation ticks. Enter a positive whole number: 1 checks every tick; 5 runs when the current tick is a multiple of 5, including tick 0, if other gates allow it.',
}

COMPONENT_FIELDS = {
    ('Position', 'x'): 'Horizontal position in world units, increasing to the right. Fractions locate an entity inside a cell.',
    ('Position', 'y'): 'Vertical position in world units, increasing down the grid. Fractions locate an entity inside a cell.',
    ('Appearance', 'color'): 'RGB color used to draw this entity in the Simulation viewport.',
    ('Appearance', 'size'): 'Entity marker size used by the renderer. Enter a whole number at least 1.',
    ('Parent', 'entity'): 'Parent in the editor entity hierarchy. Use a live full ID or 0 for no parent. An entity cannot parent itself or create a cycle; clearing this reference removes Parent.',
    ('Brain', 'kind'): 'Registered decision policy name. Configure Brain provides parameter forms for supported policies. Behavior requires the corresponding enabled systems/modules.',
    ('Brain', 'params'): 'Policy configuration as a JSON object. Keys depend on the selected Brain kind; Configure Brain explains supported parameters.',
    ('Mover', 'speed'): 'Movement speed in world units per simulated time unit; terrain movement cost can reduce the distance traveled.',
    ('Mover', 'energy_per_unit'): 'Energy charged per world unit of actual movement. A value of 0 makes movement free of this distance cost.',
    ('Energy', 'value'): 'Current energy available for actions and survival. Enabled metabolism/reproduction systems may consume or replenish it.',
    ('Energy', 'max'): 'Upper bound used when engine helpers add energy. Editing this number alone does not immediately clamp the current value.',
    ('Metabolism', 'basal'): 'Energy consumed per simulated time unit by the enabled basal metabolism system. A value of 0 disables this ongoing energy cost.',
    ('Metabolism', 'diet'): 'JSON object mapping resource-layer names to energy gained per consumed unit, for example {"food": 2.0}. Missing resources provide no energy through the metabolism handler.',
    ('Age', 'value'): 'Elapsed age in simulated time units. The enabled ageing system adds dt each tick.',
    ('Age', 'lifespan'): 'Maximum age in simulated time units. 0 disables death from old age; a positive lifespan is checked by the enabled ageing system.',
    ('Reproduction', 'threshold'): 'Minimum current energy needed for reproduction eligibility. The parent also pays the configured cost plus offspring_energy.',
    ('Reproduction', 'cost'): 'Additional energy cost paid by the parent on reproduction, on top of offspring_energy.',
    ('Reproduction', 'offspring_energy'): 'Starting energy assigned to the child and charged to the parent. The child’s energy maximum is raised if necessary to hold it.',
    ('Reproduction', 'cooldown'): 'Minimum simulated time between reproduction attempts that pass eligibility. The reproduction timer must reach this value.',
    ('Reproduction', 'mutation_rate'): 'Standard deviation of relative Gaussian mutation applied to Genome gene values in the child. Use 0 for no mutation; allowed range is 0 to 1.',
    ('Reproduction', 'spawn_radius'): 'Maximum random offset along each world axis for child placement. The candidate is clipped inside the world and accepted only on passable terrain.',
    ('Reproduction', 'auto'): 'When true, the enabled reproduction system requests reproduction automatically once energy, timer and population checks pass. False still permits explicit reproduction actions.',
    ('Reproduction', 'timer'): 'Simulated time accumulated toward the reproduction cooldown. Enabled reproduction processing advances it by dt and resets it after reproduction.',
    ('Genome', 'genes'): 'JSON object mapping numeric Component.field targets to inherited gene values, for example {"Mover.speed": 1.0}. Reproduction mutates these values and writes the corresponding child fields within their metadata limits.',
}

POLICY_PARAMS = {
    ('random_walk', 'step'): 'Distance requested for each random-direction decision, in world units. Automatic uses speed × dt; an explicit 0 requests no movement.',
    ('seek_field', 'field'): 'Scalar grid layer to seek and optionally consume, such as food. Choose an existing numeric or boolean scalar layer.',
    ('seek_field', 'radius'): 'How far to inspect nearby grid cells when searching for a stronger signal, measured in whole cell units.',
    ('seek_field', 'bite'): 'Maximum amount requested for one consumption action. Actual consumption is limited by the field value at the current position.',
    ('seek_field', 'eat_threshold'): 'Minimum field value at the current position that permits eating when the entity is hungry and eat is enabled.',
    ('seek_field', 'min_signal'): 'Minimum improvement above the current nonnegative signal needed to seek a nearby cell. If no candidate qualifies, the policy falls back to a random walk.',
    ('seek_field', 'avoid_impassable'): 'Exclude blocked terrain cells from the candidate signal search. Movement still follows the enabled movement systems and their terrain checks.',
    ('seek_field', 'eat'): 'Allow consumption at the current position when the signal and hunger checks pass. Unchecked means seek without requesting consumption.',
    ('go_to', 'x'): 'Destination horizontal world coordinate. Outside or unreachable destinations are allowed by this form but may yield no path.',
    ('go_to', 'y'): 'Destination vertical world coordinate. Outside or unreachable destinations are allowed by this form but may yield no path.',
    ('go_to', 'arrive'): 'Distance from the destination, in world units, at which navigation is considered finished.',
    ('go_to', 'retry'): 'Ticks to wait before trying again after a failed path search. A value of 0 allows another attempt at the next decision.',
    ('callable', 'fn'): 'Name of a registered decision function. Select a function already available to this world; browsing this list does not call it.',
    ('rule', 'rules'): 'Ordered rule definitions as a JSON array or rules/aliases envelope. The first matching rule supplies its requests. Use the condition/action tools for supported structured edits.',
    ('rule', 'aliases'): 'Optional JSON object mapping readable operand names to existing operands, for example {"fuel": "Energy.value"}. null uses the existing envelope/built-in alias behavior.',
}

ACTION_PARAMS = {
    ('move', 'dx'): 'Requested horizontal displacement in world units. Positive moves right; negative moves left. Movement systems may limit or reject it.',
    ('move', 'dy'): 'Requested vertical displacement in world units. Positive moves down; negative moves up.',
    ('move_to', 'x'): 'Absolute horizontal destination in world units for the movement request.',
    ('move_to', 'y'): 'Absolute vertical destination in world units for the movement request.',
    ('go_to', 'x'): 'Absolute horizontal destination for terrain-aware navigation.',
    ('go_to', 'y'): 'Absolute vertical destination for terrain-aware navigation.',
    ('consume', 'field'): 'Existing scalar numeric or boolean layer to consume at the entity’s position, for example food.',
    ('consume', 'amount'): 'Maximum quantity to remove from that cell. Enter a positive amount to consume; 0 is accepted by the form but rejected as nothing to consume at runtime.',
    ('emit', 'field'): 'Existing scalar numeric or boolean layer changed at the entity’s position.',
    ('emit', 'amount'): 'Quantity added to the cell. Negative values subtract; layer limits and dtype still apply.',
    ('attack', 'target'): 'Live target entity ID. At execution, both entities need Position and the target must be within range. Use Choose to browse IDs.',
    ('attack', 'damage'): 'Damage value sent in the attacked event. Enabled combat handlers determine its effect.',
    ('attack', 'range'): 'Maximum attack distance in world units; the action checks current positions at execution time.',
    ('attack', 'steal'): 'Steal value carried by the attacked event for enabled combat handlers to process.',
}


def preview(value, limit=100):
    """Format supported defaults without calling factories or arbitrary repr."""
    try:
        text = json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError, OverflowError, RecursionError):
        return 'a value of type ' + type(value).__name__
    return text if len(text) <= limit else text[:limit] + '…'


def format_help(kind, info=None, choices=(), *, required=False):
    text = FORMATS.get(kind, FORMATS['json'])
    declared = str(getattr(info, 'type', '')).replace(' ', '')
    if kind == 'json' and (declared == 'dict' or declared.startswith(('dict[', 'Dict[', 'typing.Dict['))):
        text = 'Enter a JSON object, for example {"amount": 5}. Keys and text values need double quotes. Python None is written null.'
    if choices and kind != 'entity':
        text += '\nAvailable values: ' + ', '.join(preview(item, 45) for item in choices[:8])
        if len(choices) > 8:
            text += ', …'
    if info is not None:
        if getattr(info, 'min', None) is not None:
            text += f'\nMinimum: {info.min} (inclusive).'
        if getattr(info, 'max', None) is not None:
            text += f'\nMaximum: {info.max} (inclusive).'
        if hasattr(info, 'default') and not required and not getattr(info, 'meta', {}).get('required'):
            text += '\nRegistered default: ' + preview(info.default)
        default = getattr(info, 'default', None)
        if kind in ('tuple', 'vec2') and isinstance(default, (list, tuple)):
            text += f'\nExpected item count: {len(default)}.'
            if kind == 'tuple' and default and all(type(item) is int for item in default):
                text += ' Items must be whole numbers.'
        tip = getattr(info, 'tooltip', '')
        if tip:
            text = tip + '\n' + text
    return text


def parameter_help(family, name, info, kind, choices=(), *, checkbox=False, required=False):
    purposes = POLICY_PARAMS if family == 'brain' else ACTION_PARAMS
    purpose = purposes.get((name, info.name), 'Parameter for the selected decision policy or action request.')
    syntax = ('Check for true; leave unchecked for false.' if checkbox else format_help(kind, info, choices, required=required))
    return purpose + '\n' + syntax


def layer_storage_help(layer):
    dtype = str(layer.dtype)
    size = layer.dtype.itemsize
    kind = layer.dtype.kind
    storage = ('decimal numbers' if kind == 'f' else 'whole numbers' if kind in 'iu' else
               'true/false values' if kind == 'b' else 'values of this data type')
    text = f'Layer storage: {dtype} stores {storage} using {size} bytes per item.'
    if not layer.shape:
        text += '\nCell shape () means one number/value per cell; it does not mean an empty grid.'
    else:
        text += f'\nCell shape {layer.shape} describes the values inside each cell, not the world dimensions.'
    return text


def field_help(key, kind, *, info=None, choices=(), readonly=False, world=None):
    """Describe an existing binding without evaluating its getter or policy."""
    purpose = ''
    if key.startswith('setting.'):
        name = key[len('setting.'):]
        purpose = WORLD_SETTINGS.get(name, 'Additional world configuration stored with the scene.')
    elif key.startswith('resource.'):
        name = key[len('resource.'):]
        purpose = RESOURCES.get(name, 'Shared world resource used by simulation systems. Expected structure depends on the systems that consume it.')
    elif key.startswith('layer.'):
        purpose = LAYER_FIELDS.get(key.rsplit('.', 1)[-1], 'An additional layer property stored as JSON data.')
        if '.props.' in key:
            purpose = LAYER_PROPS.get(key.rsplit('.props.', 1)[-1], 'An additional named layer property stored as JSON data.')
        if world is not None:
            candidates = [name for name in world.layers if key.startswith('layer.' + name + '.')]
            if candidates:
                purpose += '\n' + layer_storage_help(world.layers[max(candidates, key=len)])
    elif key.startswith('terrain.'):
        purpose = TERRAIN_FIELDS.get(key.rsplit('.', 1)[-1], 'Terrain definition property.')
    elif key.startswith('system.'):
        purpose = SYSTEM_FIELDS.get(key.rsplit('.', 1)[-1], 'Configuration of the selected scheduled system.')
    elif key.startswith('module.'):
        purpose = 'Enable or disable systems owned by this module. Enter true or false. This does not unload its code or remove component data.'
    elif info is not None:
        purpose = COMPONENT_FIELDS.get((getattr(info, 'component', ''), info.name), 'Data stored on this entity’s component instance. Changing it does not change the component type’s default.')
    parts = [purpose]
    if readonly:
        parts.append('Read-only: this row is for inspection. There is no Apply operation here.')
    else:
        syntax = format_help(kind, info, choices)
        if key.startswith('layer.') and key.rsplit('.', 1)[-1] in ('min', 'max') and '.props.' not in key:
            syntax = 'Expected JSON number (for example 0 or 100.0), or null to remove this bound.'
        elif key.startswith('layer.') and key.endswith('.color') and '.props.' not in key:
            syntax = 'Expected an RGB JSON array such as [255, 80, 0], or null. Each channel is between 0 and 255.'
        elif key.startswith('terrain.') and key.endswith('.props'):
            syntax = 'Expected a JSON object with double-quoted keys, for example {"fertility": 1.5}.'
        parts.append(syntax)
        parts.append('Apply or Enter validates and commits this field to the shared scene history. Escape discards its draft; Tab moves focus without applying. Save the scene/project separately to write it to disk.')
    return '\n\n'.join(part for part in parts if part)


SCHEMA_COLUMNS = (
    'Field name: a unique normalized Python identifier, for example amount or target. Do not start with an underscore or use a Python keyword.',
    'Field type: choose a supported type. This controls validation, editing and serialization of every instance.',
    'Default as JSON matching the supported field type. Examples: 10.0, true, "idle", or [255, 128, 0]. Text needs double quotes. Blank or null selects the type’s automatic default; it does not make the field nullable.',
    'Optional inclusive minimum for float/int fields only. Enter a finite number such as 0, or leave blank for no minimum. It must not exceed Max.',
    'Optional inclusive maximum for float/int fields only. Enter a finite number such as 100, or leave blank for no maximum. It must not be below Min.',
    'Human-readable field explanation shown in the instance inspector. Use ordinary text; include units and purpose.',
    'For choice fields, enter a JSON array of distinct nonempty strings, for example ["idle", "seek"]. The default must be one of these values. For every other type, leave this as [].',
)

RULE_OPERAND_HELP = ('Choose a supported operand or type one: Energy.value, an existing alias such as energy, '
                     'field:food for a scalar layer at the entity, terrain, random, a finite number such as 20, '
                     'or a quoted text literal such as "land". Layer and component field names must exist. '
                     'This edits the detached condition draft; it does not evaluate the condition or draw a random value.')
RULE_OPERATOR_HELP = ('Comparison: < less than; <= at most; > greater than; >= at least; == equal; != unequal. '
                      'All condition rows must pass (AND). Use conditions in Brain draft returns the draft; '
                      'Apply Brain configuration commits it to the scene.')

PROMPT_HELP = {
    'add component instance': 'Initial constructor fields as a JSON object, for example {"value": 10}. Keys must match fields accepted by the selected component. {} uses its defaults. OK validates and attaches the component as an undoable scene edit.',
    'rename entity': 'Display name for this entity, entered as ordinary text without quotes. Its full ID stays unchanged. OK commits the rename through scene Undo; Cancel keeps the current name.',
    'parent entity': 'Choose a live parent from the list, or the no-parent entry. OK validates and applies the hierarchy change. Self-parenting and cycles are rejected; this does not change world positions.',
    'save scene by path': 'Destination scene file path, for example /home/you/simulations/main.scene.json. Absolute and relative paths are accepted as plain text without quotes. OK starts Save scene, including pending-draft review; an existing destination file may be replaced.',
    'open scene by path': 'Existing scene/world file path, for example /home/you/simulations/main.scene.json. Enter plain text without quotes. OK reviews current work before replacing the shared scene.',
    'open project by path': 'Existing project folder containing project.json, for example /home/you/simulations/habitat. Enter the folder path without quotes. OK reviews current work before opening that project.',
}


# Context uses real widget attribute names so identically named buttons in
# different windows can explain their own operation rather than generic labels.
CONTROL_HELP = {
    'EntitiesWindow': {
        'search': 'Filter entities by name text or an exact complete generational ID. Example: Agent or 4294967297. Filtering does not delete or deselect hidden entities.',
        'component_filter': 'Require every listed registered component. Enter comma-separated names, for example Position, Brain. An entity must have both to match.',
        'field_search': 'Filter the selected entity’s instance fields by component or field name, for example Energy or Position.x. This does not change field values.',
        'tree': 'Select entities to inspect. Ctrl/Shift select multiple entries. Branch arrows expand or collapse hierarchy only. The full ID includes its generation; a recycled slot is a different entity.',
        'components': 'Choose a registered component type for Add, Remove, Reset, Copy/Paste or Open type. Instance edits are made below; type definitions live in Components.',
        'first_row': 'One-based first row to display in the complete filtered hierarchy. Up to 400 rows are shown at once; this changes browsing only.',
        'multi_fields': 'Fields shared by all selected entities. <mixed> means their current values differ. Edit all validates every target before one atomic undoable edit.',
    },
    'ComponentsWindow': {
        'catalog': 'Registered component type definitions, their owners and usage counts. Select a type to inspect its fields. This does not select one entity instance.',
        'details': 'Read-only type documentation, defaults, limits, serialization hints and source ownership. Edit instance values in Entities; user schema definitions use Edit user type.',
    },
    'SystemsWindow': {
        'tree': 'Actual schedule order: stage, numeric order, then registration sequence. Every is a tick frequency; Gate explains whether it can run. Selecting a row does not execute it.',
        'details': 'Read-only system documentation and declared reads/writes. Those declarations describe intent; they do not automatically create dependency ordering.',
        'plugins': 'Select a project Python plugin to inspect, edit or explicitly reload. Saving source does not activate its changes.',
        'diagnostics': 'Read-only plugin activation and scheduler diagnostics. Errors here do not authorize executing another saved version.',
    },
    'WorldWindow': {
        'layers': 'Grid layer to paint, for example terrain, food or heat. This chooses the target; it does not paint anything yet.',
        'terrains': 'Registered terrain name to paint. Choosing it selects the terrain layer and its integer ID as the brush value.',
        'overlay': 'Show or hide a numeric overlay of the selected layer in Simulation. This changes the view, not the stored grid.',
        'brush_value': 'Value painted into each cell. Enter a JSON number such as 5 or a matching numeric vector such as [1, 0]. Valid changes update the shared brush automatically without painting. Invalid input is outlined in red and pauses painting. For terrain, use the Terrain selector to choose a valid terrain ID.',
        'brush_radius': 'Brush radius in world units, from 0 to 512. Example: 1.5. Zero still affects the cell under the pointer.',
        'brush_mode': 'set replaces values; add increases existing values; erase restores the layer default, which is not always zero.',
        'brush_shape': 'circle affects cells within the brush radius; square uses a square footprint. Painting is clipped to the world boundary.',
        'tabs': 'Settings/resources controls shared simulation values; Layers edits field definitions; Terrain edits named terrain definitions. Numeric grid values are painted in Simulation.',
    },
    'ContextTools': {
        'tool': 'Choose Select, Paint, Place prefab, Sample cell, rectangle/line painting, fill-region selection or box selection. Use the chosen tool in the Simulation viewport.',
        'snap': 'Align the primary entity or prefab placement to cell centers, such as (2.5, 3.5). Group movement preserves offsets between selected entities.',
        'prefabs': 'Reusable component template to place in the world. Choosing a prefab does not create an entity until you place it in Simulation.',
        'count': 'How many prefab instances one placement creates: a whole number from 1 to 100. All instances must fit inside the world.',
        'spacing_x': 'Horizontal distance between instances in a prefab batch, in world units. Negative values place later instances to the left.',
        'spacing_y': 'Vertical distance between instances in a prefab batch, in world units. Negative values place later instances upward.',
        'layers': 'Existing grid layer that painting will change. Selecting it changes brush context only.',
        'sample_layers': 'Layer to sample. Click a cell to copy its value into the brush; sampling does not change grid data.',
        'value': 'Brush value as finite numeric JSON, for example 1.5 or [1, 0] for a matching vector layer. Valid changes update automatically without painting. Invalid input is outlined in red and pauses painting until corrected.',
        'radius': 'Brush radius in world units, between 0 and 512. A radius of 0 still affects the pointed-to cell.',
        'mode': 'set replaces values; add adds the value; erase restores the layer default. A complete stroke is one Undo operation.',
        'shape': 'Choose a circle or square footprint for brush painting. Rectangle and fill-region tools define their own area.',
    },
    'SchemaDraftDialog': {
        'name': 'Unique normalized Python identifier starting with an uppercase letter, for example HeatSensor. Do not use a keyword, start with an underscore or collide with a registered type. Existing type names cannot be renamed here.',
        'category': 'Grouping label for the component browser, for example user or sensing. This does not change simulation behavior.',
        'doc': 'Human-readable description of the component type. Enter ordinary text.',
        'fields': 'Each row defines a field: identifier name, supported type, JSON default, optional numeric Min/Max and tooltip. Choice fields need distinct nonempty string choices such as ["idle", "seek"]; other types use []. Bounds may be blank. This edits a type and may migrate many instances.',
        'migration_preview': 'Read-only review of affected instances/prefabs and field conversions. Preview does not change the scene; the subsequent Apply commits the reviewed migration.',
        'apply_button': 'Validate and apply the reviewed component schema migration to affected entities and prefabs as one undoable scene edit. Preview migration first; changing the definition requires a new preview. Save the scene/project separately.',
    },
    'EntityCreatorDialog': {
        'preset': 'Marker supplies Position and Appearance. Organism adds Brain, Mover and Energy. Advanced lets you choose registered components. Component data alone does not enable behavior systems.',
        'name': 'Optional display name for the new entity. Leave blank to use an unnamed entity.',
        'x': 'Initial horizontal coordinate, in world units from 0 up to but excluding the world width. Example: 2.5 is the center of column 2.',
        'y': 'Initial vertical coordinate, in world units from 0 up to but excluding the world height. Example: 3.5 is the center of row 3.',
        'components': 'In Advanced, check the registered components to attach. Position is required. Select a preset above to use a predefined component set.',
        'fields': 'Check Override to supply an optional initial field value; required fields must be supplied. Values follow their displayed type. Unchanged defaults/factories are evaluated only when Create is confirmed.',
    },
    'TerrainGeneratorDialog': {
        'recipe': 'Noise bands produces spatially varying terrain; Feature blobs places seeded circular features on a base terrain.',
        'seed': 'Nonnegative decimal whole number with no spaces or sign, for example 0 or 42. The same seed and controls reproduce the same preview without drawing from the world RNG.',
        'base': 'Existing terrain type used for the background/base of the generated grid.',
        'feature': 'Existing terrain type used for the generated noise band or blobs.',
        'scale': 'Noise feature size. Enter a positive number from 0.000001 to 4096. Larger values make broader spatial features.',
        'octaves': 'Number of noise detail levels, from 1 to 8. Additional levels add detail and generation work.',
        'count': 'Number of feature blobs to attempt, from 0 to 1000. Blobs may overlap or be clipped by world boundaries.',
        'radius_min': 'Minimum blob radius in world units. Must be positive and no greater than Maximum radius.',
        'radius_max': 'Maximum blob radius in world units. Must be positive and at least Minimum radius.',
        'preview': 'Detached generated terrain candidate. Only Apply generated terrain replaces the world terrain grid; entities and unrelated layers are preserved.',
    },
    'BrainConfigDialog': {
        'kind': 'Registered decision policy. Supported built-ins offer typed parameters; custom policies may use JSON configuration. Choosing a policy here does not execute it.',
        'advanced_toggle': 'Switch between supported typed controls and advanced JSON parameters. JSON must be a finite object and follow the policy’s constructor/configuration contract.',
        'advanced': 'Policy parameter JSON object, for example {"step": 0.5}. Keys depend on Brain kind. Custom policy constructors are not executed by this form.',
        'automatic_step': 'For random_walk, use Mover speed (or default_speed) multiplied by dt. Uncheck to enter a fixed step; 0 means no movement, not automatic movement.',
    },
    'RuleConditionsDialog': {
        'rules': 'Select the rule whose conditions to edit. Rules are checked in order; the first matching rule supplies its actions.',
        'conditions': 'Each row compares a left and right operand. All rows must pass (AND). Operands include supported component fields, aliases and finite literals. Empty conditions mean Always.',
        'advanced': 'Read-only JSON view of the selected rule. Unsupported expressions are preserved rather than rewritten by this form.',
    },
    'RuleActionsDialog': {
        'rules': 'Rules run in order; the first match supplies its ordered actions. An earlier Always rule can hide later rules.',
        'actions': 'Ordered actions returned by this rule. Select an entry to edit its parameters. These requests execute only when enabled world systems process them.',
        'preset': 'Example rule set to append after current rules. Review the existing order before using an example.',
        'spec_type': 'Choose an action request or a delegate policy configuration. Selecting a type does not execute it.',
        'spec_kind': 'Registered action or supported delegate policy. Its typed parameter fields appear below.',
        'advanced': 'Read-only JSON view of unsupported or advanced action data. Existing unsupported data stays intact.',
    },
    'SourceDraftDialog': {
        'editor': 'Python source buffer for one owned project file. Editing changes only this buffer. Check syntax compiles without running it; Save source writes it; explicit Reload reviews and executes the saved version. Ctrl+S here saves this source file.',
    },
    'SourceActivationDialog': {
        'saved_text': 'Read-only exact saved Python bytes being reviewed for execution. Reload uses this reviewed version, not an unseen later file edit.',
        'pending_text': 'Read-only pending buffer text for comparison with the saved version. Choose Save and Reload only if this is the version you want to activate.',
    },
    'ProjectDestinationDialog': {
        'name': 'Project display name, for example Habitat. It is stored in project.json; it need not match the folder name.',
        'folder': 'Path of a new folder that does not already exist, for example /home/you/simulations/habitat. Its parent must exist. Use Choose parent folder to browse, then supply the new folder name.',
        'browse': 'Choose the existing directory that will contain the new project folder. This does not create or save the project yet.',
    },
    'ProjectSettingsDialog': {
        'name': 'Nonempty project display name. Save settings writes it to project.json separately from scene Undo.',
        'startup': 'Existing scene opened when the project is reopened. Choosing it does not switch the scene currently being edited.',
    },
    'SystemTemplateDialog': {
        'name_input': 'Unique Python identifier for the new system/plugin, for example move_agents. Use letters, digits and underscores; start with a letter and do not use a Python keyword.',
        'stage_input': 'Existing stage where the new system will run after activation. Template defaults are order 50 and every 1 tick.',
        'source_preview': 'Read-only Python template preview. Create file writes a new owned project plugin; it does not register or execute it.',
    },
    'NewWorldDialog': {
        'width': 'Horizontal grid cells, from 1 to 1024. Example: 64. Dimensions are fixed after world creation in this editor.',
        'height': 'Vertical grid cells, from 1 to 1024. Example: 64. More cells require more layer memory.',
        'seed': 'Nonnegative whole-number random seed, for example 0 or 42. The same seed and starting choices reproduce the initial world.',
        'template': 'Empty world creates terrain and enabled built-ins without agents. Moving agents adds up to 12 configured example agents.',
        'create_button': 'Confirm this new-world specification. The editor reviews pending work before replacing the shared scene. No world is created just by typing here.',
    },
    'WelcomeDialog': {'recent_tree': 'Previously opened project folders and their availability. Select one to open or locate it; removing a recent entry does not delete project files.'},
    'SourceConflictDialog': {'disk_text': 'Read-only contents of the reviewed file on disk. Use reviewed disk replaces the retained buffer; Overwrite reviewed file writes the buffer only if the reviewed file is still current.'},
    'AppearanceDialog': {
        'theme': 'Choose Light or High contrast. This affects editor presentation, not terrain/entity colors or saved scene data.',
        'font_points': 'Editor text size, from 8 to 22 points. Large values may require scrolling in existing panels.',
    },
    'EntityReferenceDialog': {'search': 'Filter live targets by name or full ID. A target must still be live when Use target is confirmed.',
                              'targets': 'Choose a live entity. Full IDs include generation information; 0 means no reference. Parent cycles and self-parenting are rejected.'},
    'ComponentPasteDialog': {'reference_policy': 'Clear sets copied entity references to 0. Preserve is allowed only for live full IDs in the same document.',
                             'preview': 'Read-only preview of clipboard component data. Paste changes existing editable fields as one undoable edit; runtime caches are excluded.'},
    'ProjectBrowser': {'tree': 'Project files grouped by purpose. Double-click a scene to open it after reviewing pending edits. Other file types show their location; browsing does not execute Python.'},
    'RecoveryDialog': {'tree': 'Saved recovery captures of committed supported Edit data. Raw field drafts and unsaved Python buffers are not included.',
                        'details': 'Read-only capture identity, status, supported contents and any Python prerequisites required for restoration.'},
    'ActionSearchDialog': {'search': 'Type words from an editor command, shortcut or explanation, for example terrain or save project.',
                          'results': 'Select a matching command. Unavailable commands explain their reason and cannot run until their prerequisites are met.'},
}

BUTTON_HELP = {
    'Apply': 'Validate and commit the current field draft in memory as an undoable scene edit. Save the scene/project separately.',
    'Discard': 'Discard this unapplied field draft and reload the current value. This does not undo an already applied edit.',
    'Reset field': 'Restore the registered default for this component instance. Apply or discard a pending draft first. Undo restores the previous value.',
    'Choose target': 'Browse live entity references by name and full ID. Choosing a target applies the reference to this field.',
    'Frame target': 'Center the Simulation camera on the referenced entity if it has a valid Position. This does not edit the scene.',
    'Clear': 'Clear this entity reference to 0. For Parent, this removes the Parent component. Undo restores the previous reference.',
    'Create': 'Open the entity creation form to choose a preset, position, components and initial field overrides. Confirm Create entity to add it to the scene.',
    'Duplicate': 'Create independent copies of selected entities through the shared undoable scene history.',
    'Rename': 'Change the selected entity’s display name. Its full entity ID remains the same.',
    'Parent': 'Choose a parent for the selected entity. Cycles and self-parenting are rejected; this edits hierarchy data.',
    'Delete': 'Delete the selected entities through the shared history. Undo restores supported authored entity data.',
    'Expand all': 'Expand hierarchy branches in the current browser. This changes presentation only.',
    'Collapse all': 'Collapse hierarchy branches. Hidden descendants remain in the world and may remain selected.',
    'Earlier rows': 'Show the previous range of up to 400 hierarchy rows. No entities are removed.',
    'Later rows': 'Show the next range of up to 400 hierarchy rows. Use First row to jump farther.',
    'Reveal primary': 'Navigate the hierarchy to the primary selected entity, expanding ancestor context as needed.',
    'Add component': 'Attach the chosen registered component type to the selected entity. Required initial values are requested; Undo removes the attachment.',
    'Remove component': 'Remove the chosen component instance from the entity. Undo restores it; the registered type remains available.',
    'Reset component': 'Restore supported registered defaults on the selected component instance as one undoable edit.',
    'Open type in Components': 'Open the selected component’s type definition in Components. Instance data stays unchanged.',
    'Copy component data': 'Copy editable serialized component fields as structured clipboard data. Runtime caches are excluded.',
    'Paste component data': 'Review clipboard component data and reference handling, then apply validated fields as one undoable edit.',
    'Configure Brain': 'Open typed policy parameters and rule tools for the selected entity’s Brain. A separate Apply commits the configuration.',
    'View component source': 'Inspect the Python source defining this component. Inspection does not execute code.',
    'View Python source': 'Inspect the selected type’s defining Python source. This view is read-only.',
    'New user type': 'Create a component schema draft. Review migration and Apply to register the type and commit affected scene data.',
    'Edit user type': 'Edit the selected user schema. Changes may migrate many instances/prefabs and require a reviewed Apply.',
    'Delete user type': 'Review deletion of a user schema and its supported usages. Undo restores the committed deletion.',
    'View system Python source': 'Inspect the selected system function’s Python source without executing it.',
    'Edit selected plugin source': 'Open a retained editable buffer for an owned project Python file. Source Save is separate from scene/project Save.',
    'Reload plugin': 'Review and execute saved trusted Python. Compatible state is retained; incompatible class changes or removed systems can clear scene Undo.',
    'Create custom system': 'Review and create a new project plugin file. Registration and execution require explicit activation afterward.',
    'Paint in Simulation': 'Select the Paint tool for use in the Simulation viewport. Brush settings already update automatically. Drag a stroke in Simulation to paint; a complete stroke is one Undo operation.',
    'Fill selected region': 'Fill the currently selected cell region using the active layer, value and operation as one undoable edit.',
    'Clear region': 'Clear the viewport’s selected fill area. Stored layer data stays unchanged.',
    'Define layer': 'Add a grid field using a JSON object, for example {"name":"heat","dtype":"float32","default":0}. Optional shape describes values per cell, not grid dimensions.',
    'Define terrain': 'Register a terrain type using JSON, for example {"name":"water","id":1,"move_cost":2,"passable":true,"color":[40,90,180]}. IDs must be distinct whole numbers from 0 to 32767.',
    'Generate terrain': 'Open seeded noise/blob preview. Applying the candidate replaces terrain as one undoable edit and preserves entities and other layers.',
    'Preview terrain': 'Generate a detached candidate from the current seed and controls. This does not change terrain or consume the world RNG.',
    'Apply generated terrain': 'Replace the terrain grid with the reviewed current preview as one undoable edit. Entities and unrelated layers remain intact.',
    'Create entity': 'Validate the selected components and overrides, then create one entity in the world. Undo removes the new entity.',
    'Apply Brain configuration': 'Validate this Brain draft and commit its kind/parameters as one undoable scene edit. No policy is executed by Apply.',
    'Apply to all': 'Validate this value against every selected target, then commit one atomic undoable edit. One invalid or stale target prevents the batch.',
    'Use actions in Brain draft': 'Return edited actions to the parent Brain draft. The scene changes only after Apply Brain configuration.',
    'Use conditions in Brain draft': 'Return edited conditions to the parent Brain draft. The scene changes only after Apply Brain configuration.',
    'Check syntax': 'Compile the current source buffer to report Python syntax errors. This does not execute code or save the file.',
    'Save source': 'Compile and write this source file. This does not activate the new code or add a scene Undo entry.',
    'Create file': 'Write the reviewed system template to a new project .py file without overwriting, importing or executing another file.',
    'Save and Reload': 'Save the reviewed source buffer, then explicitly execute that saved version. Review activation/migration diagnostics afterward.',
    'Reload saved version': 'Execute the explicitly reviewed saved Python version. Retained unsaved buffer text is kept separately.',
    'Save project copy': 'Build a complete project copy in a new folder and continue editing it. Saved Python files are copied; unsaved source buffers are separate.',
    'Save settings': 'Write the project name/startup scene to project.json. This does not save the current scene or change its Undo history.',
    'Continue': 'Validate the project name and new destination, then continue to world creation. The destination must not already exist.',
    'Apply appearance': 'Apply and save editor font/theme preferences. Scene data, simulation state and world Undo remain unchanged.',
    'Cancel': 'Close this dialog without applying its detached changes. Previously committed edits and explicitly saved files remain as they were.',
    'Close': 'Close this tool or view. Only its explicit Apply/Save actions change authored data or files.',
    'Refresh files': 'Rescan project file locations. Listing files does not execute Python or load a different scene.',
    'Open selected scene': 'Review pending current work, then open the selected scene across all shared editor windows.',
    'Restore': 'Review and restore supported data from the selected recovery capture. The recovered scene is dirty until explicitly saved.',
    'Keep': 'Keep this recovery capture available; leave the current document unchanged.',
    'Dismiss': 'Dismiss the selected recovery capture. This does not undo or change the current scene.',
    'Reset timing totals': 'Clear cumulative runtime timing measurements only; keep the last observed system pass and all scene data.',
    'Profile system timing': 'Measure elapsed time for enabled systems when the simulation next runs. Profiling adds measurement overhead; it does not run extra ticks or create a scene Undo entry.',
    'Run selected action': 'Run the selected available editor command, using its normal validation and pending-work review. Unavailable commands explain their prerequisites.',
    'Use target': 'Confirm the selected live entity ID for the reference picker. The owning form decides whether it applies immediately or stays in a detached draft.',
    'Add field': 'Append a field definition to this detached component schema. Give it a unique identifier, supported type and matching JSON default before reviewing migration.',
    'Remove field': 'Remove the selected field from this schema draft. Preview migration to review the effect on existing instances and prefabs before Apply.',
    'Preview migration': 'Validate this complete component definition and show proposed conversions for existing entities and prefabs. This does not register a type or change live data.',
    'Edit rule conditions': 'Edit AND comparisons for existing rules in a child draft. Return the conditions to this Brain form, then Apply Brain configuration to change the scene.',
    'Edit rule actions and examples': 'Edit ordered rule requests or append an example rule set in a child draft. Return it to this Brain form, then Apply Brain configuration to change the scene.',
    'Add rule': 'Append an Always rule to the detached rule draft. Earlier matching rules take priority, so review conditions and order before applying the Brain.',
    'Remove rule': 'Remove the selected rule and its requests from this detached draft. The scene changes only when the parent Brain configuration is applied.',
    'Rule up': 'Move this rule earlier in the detached rule list. The first matching rule wins, so order can change behavior after Apply.',
    'Rule down': 'Move this rule later in the detached rule list. An earlier Always rule can prevent it from matching.',
    'Add action': 'Append an action request to the selected draft rule. Choose its kind and valid parameters. This does not execute the request.',
    'Remove action': 'Remove the selected request from the detached rule draft; remaining requests keep their relative order.',
    'Action up': 'Move the selected request earlier within this draft rule. Requests are processed in the listed order when the rule matches.',
    'Action down': 'Move the selected request later within this draft rule.',
    'Append example': 'Append the selected example’s rules after the existing draft rules. Review their conditions, parameters and order before applying the Brain.',
    'Add condition': 'Append a comparison to this rule’s detached condition draft. All conditions must pass; an empty list means Always.',
    'Remove': 'Remove the selected condition row from this rule draft. Remaining comparisons still use AND; no comparisons means Always.',
    'Move up': 'Move the selected condition earlier within this draft’s AND comparisons. This may affect which operands are evaluated before a failed comparison.',
    'Move down': 'Move the selected condition later within this draft’s AND comparisons.',
    'Open owning plugin in Systems': 'Open this type’s owning project plugin in Systems for explicit source editing. Compiling/saving source and activating it are separate operations.',
    'Review conflicting drafts': 'Review retained field/type/source drafts whose target or base changed. Resolve those conflicts before a document replacement or incompatible edit.',
    'Python buffers': 'Show retained source buffers, including unapplied or conflicted text. Saving the scene/project does not write these Python buffers.',
    'Keep drafts': 'Close this review and retain all listed unapplied drafts. The pending operation remains canceled.',
    'Discard listed conflicts': 'Discard the listed stale drafts so a subsequent operation can proceed. This does not undo previously committed scene edits.',
    'Use reviewed disk': 'Replace this retained source buffer with the reviewed disk contents if that version is still current. This discards the buffer draft without executing Python.',
    'Overwrite reviewed file': 'Write the retained source buffer over the explicitly reviewed disk version after syntax validation. Refuse if disk changed again; this does not activate Python.',
    'Open file in external editor': 'Launch the configured external editor for this file. Save externally, then review disk changes before using or activating them here.',
    'Discard buffer': 'Discard the retained unsaved Python text and reload the saved source file. This does not undo prior file saves or reload running code.',
    'Hide buffer': 'Hide this source window while retaining its unsaved text for later. Hiding does not save or activate code.',
    'Reload reviewed saved disk': 'Execute the explicitly reviewed saved Python file. Unsaved retained buffer text stays separate. Review activation diagnostics afterward.',
    'Open project': 'Choose an existing project folder containing project.json. The shared editor reviews pending work before replacing the current project and scene.',
    'Close browser': 'Hide the project file browser. The current project and scene remain open.',
    'Choose parent folder': 'Choose the existing directory that will contain a new project folder. Selecting a parent does not create files.',
    'Refresh': 'Rescan saved recovery captures and their current status without replacing the current scene.',
    'Keep for later': 'Close recovery review and leave all captures available for later restoration.',
    'Restore selected': 'Review pending work and restore supported data from this recovery capture. Explicitly save the recovered scene afterward.',
    'Dismiss selected': 'Remove this capture from recovery availability. This does not change the open scene.',
    'Create world': 'Choose dimensions, seed and starting contents for a new world. Review pending work before replacing the shared scene.',
    'New project': 'Create a new project folder and initial world through the shared pending-work workflow. The destination must not already exist.',
    'Try example': 'Open the example world after reviewing current work. This supplies a runnable demonstration of the simulation controls.',
    'Open selected': 'Open the selected recent project if its project.json is available, after reviewing pending current work.',
    'Locate project folder': 'Find a moved or missing recent project by choosing the folder containing its project.json.',
    'Remove from recent': 'Remove the selected folder from the recent-project list only. Its project files are retained.',
    'Keep working': 'Close the welcome window and continue in the currently open scene.',
}
