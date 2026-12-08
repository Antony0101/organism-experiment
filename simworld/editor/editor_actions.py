"""One headless description of shared desktop actions and their availability."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ActionSpec:
    id: str
    label: str
    shortcut: str = ''
    help: str = ''


@dataclass(frozen=True)
class ActionState:
    enabled: bool
    reason: str = ''


ACTION_CATALOG = (
    ActionSpec('new', 'New scene', 'Ctrl+N', 'Create a world using dimensions, seed and a starting template.'),
    ActionSpec('open', 'Open scene…', 'Ctrl+O', 'Review current work and open a scene or world file.'),
    ActionSpec('open_project', 'Open project…', '', 'Review current work and choose a project folder.'),
    ActionSpec('new_project', 'New project…', '', 'Create a fresh world and save it in a new project folder.'),
    ActionSpec('save_project', 'Save project', '', 'Update the active scene, component schemas, prefab files and project metadata.'),
    ActionSpec('save_project_as', 'Save project as…', '', 'Create a project from this scene, or copy the open project into a new folder.'),
    ActionSpec('project_settings', 'Project settings…', '', 'Update the project name and startup scene.'),
    ActionSpec('save', 'Save scene', 'Ctrl+S', 'Save the authored Edit scene and completed form drafts.'),
    ActionSpec('save_as', 'Save scene as…', 'Ctrl+Shift+S', 'Choose a destination for the authored scene.'),
    ActionSpec('save_all', 'Save All review…', '', 'Review drafts across all editor windows before saving.'),
    ActionSpec('open_path', 'Open scene by path…', '', 'Enter a scene path instead of using the file picker.'),
    ActionSpec('open_project_path', 'Open project by path…', '', 'Enter a project folder path.'),
    ActionSpec('save_as_path', 'Save scene by path…', '', 'Enter a destination for Save As.'),
    ActionSpec('quit', 'Quit', '', 'Review all unsaved work before exiting.'),
    ActionSpec('undo', 'Undo', 'Ctrl+Z', 'Undo one authored change from any editor.'),
    ActionSpec('redo', 'Redo', 'Ctrl+Shift+Z', 'Redo one authored change. Ctrl+Y also works.'),
    ActionSpec('duplicate', 'Duplicate selected entities', 'Ctrl+D', 'Duplicate the selected entities as one edit.'),
    ActionSpec('delete', 'Delete selected entities', 'Delete', 'Delete the selected entities through shared history.'),
    ActionSpec('create_entity', 'Create entity…', '', 'Choose a marker, organism or registered component set before creating one entity.'),
    ActionSpec('generate_terrain', 'Generate terrain…', '', 'Preview seeded noise or blobs before applying terrain as one edit.'),
    ActionSpec('play', 'Play', 'F5', 'Preview the simulation, capturing the authored state first.'),
    ActionSpec('pause', 'Pause', 'F5', 'Pause the running preview.'),
    ActionSpec('step', 'Step', 'F10', 'Advance one simulation tick in a reversible preview.'),
    ActionSpec('stop', 'Restore Edit state', 'Shift+F5', 'Discard simulated changes and restore the captured Edit state.'),
    ActionSpec('recovery', 'Recovery captures…', '', 'Inspect, restore, dismiss or keep recovery captures.'),
    ActionSpec('welcome', 'Welcome…', '', 'Create a world, open a project or try the example.'),
    ActionSpec('browser', 'Project browser…', '', 'Browse scenes, prefabs, schemas and plugin source locations.'),
    ActionSpec('reset_layout', 'Reset workspace', '', 'Reset panel layouts and bring editor windows onto available screens.'),
    ActionSpec('preferences', 'Display preferences…', '', 'Choose a readable font size and light or high contrast theme for the desktop.'),
    *(ActionSpec('workspace.' + name, name + ' workspace', '', 'Show the ' + name + ' window set while keeping draft windows reachable.')
      for name in ('Build', 'Inspect', 'Code')),
    ActionSpec('tool.select', 'Select tool', 'Q', 'Select entities or drag the selection together as one edit.'),
    ActionSpec('tool.paint', 'Paint tool', 'B', 'Paint the active layer using the configured brush.'),
    ActionSpec('tool.spawn', 'Spawn tool', 'P', 'Place the active prefab in the world.'),
    ActionSpec('tool.eyedropper', 'Sample terrain or layer', 'I', 'Click a cell to use its value in the paint brush.'),
    ActionSpec('tool.rectangle', 'Paint rectangle', 'R', 'Drag an inclusive cell rectangle; release commits one edit. Escape cancels.'),
    ActionSpec('tool.line', 'Paint line', 'L', 'Drag an interpolated brush line; release commits one edit. Escape cancels.'),
    ActionSpec('tool.region', 'Select fill region', 'G', 'Drag to select a rectangular region, then choose Fill selected region.'),
    ActionSpec('tool.box', 'Box select entities', 'M', 'Drag a marquee; Shift adds visible entities to the selection.'),
    ActionSpec('fill_region', 'Fill selected region', '', 'Apply the current value and mode to the selected cell region as one edit.'),
    ActionSpec('fit_world', 'Fit world in viewport', 'F', 'Center the camera and fit the whole world.'),
    *(ActionSpec('window.' + role, 'Open ' + role + ' window', '', 'Open or raise the shared ' + role + ' editor.')
      for role in ('Simulation', 'Entities', 'Components', 'Systems', 'World')),
    ActionSpec('search', 'Search editor actions…', 'Ctrl+Shift+P', 'Find a command, shortcut or availability explanation.'),
)


def action_state(spec, session, *, busy=False):
    if busy:
        return ActionState(False, 'Finish the current dialog or operation first.')
    key = spec.id
    edit = session.mode == 'edit'
    if key in ('new_project', 'save_project', 'save_project_as', 'project_settings') and not edit:
        return ActionState(False, 'Restore the Edit state before creating or saving a project.')
    if key == 'project_settings' and session.project is None:
        return ActionState(False, 'Open or create a project first.')
    if key in ('undo', 'redo', 'duplicate', 'delete', 'create_entity', 'generate_terrain', 'save', 'save_as', 'save_all', 'save_as_path', 'tool.paint', 'tool.spawn', 'tool.eyedropper', 'tool.rectangle', 'tool.line', 'tool.region', 'fill_region') and not edit:
        return ActionState(False, 'Restore the Edit state before authoring or saving.')
    if key == 'undo' and not session.history.can_undo:
        return ActionState(False, 'No authored change to undo.')
    if key == 'redo' and not session.history.can_redo:
        return ActionState(False, 'No authored change to redo.')
    if key in ('duplicate', 'delete') and not session.selection:
        return ActionState(False, 'Select at least one live entity.')
    if key == 'play' and session.mode == 'play':
        return ActionState(False, 'Preview is already running.')
    if key == 'pause' and session.mode != 'play':
        return ActionState(False, 'Preview is not running.')
    if key == 'stop' and edit:
        return ActionState(False, 'Already editing; there is no preview to restore.')
    return ActionState(True)


def search_actions(query, catalog=ACTION_CATALOG):
    words = query.casefold().split()
    return tuple(spec for spec in catalog
                 if all(word in f'{spec.id} {spec.label} {spec.shortcut} {spec.help}'.casefold() for word in words))
