# Policy configuration and runtime state

EV2-024 contract, 2 December 2026.

`Brain.kind` and `Brain.params` are authored configuration. `Brain.policy` is
runtime state and is not written to scene files. A cached policy is valid only
for the configuration from which it was created. Changing either configuration
value invalidates it; the next decision constructs the new policy lazily.
Construction/invalidation must not draw from the world's random generator.
An unrelated field edit or an equal configuration preserves the valid cache.
Direct configuration edits, including nested parameter edits, are checked at
`get_policy()` as well as editor command boundaries. Explicitly installed Policy
instances are accepted as current configuration on their first use.
The stamp belongs to the Brain and includes cache-object identity, so frozen or
custom-setter policies are not modified by tracking. JSON scalar types matter:
changing `True` to `1` is an edit. Editable containers/arrays are detached for
comparison; opaque runtime-only callable/object parameters retain their identity
and must be replaced to change configuration. Calling a policy normally does
not require deep-copying a lock owned by a callable. Preview/history still
require detachable state for the restoration guarantees below.

Undo restores the previous configuration **and its captured runtime state**.
Redo restores the edited configuration and its runtime state captured at Undo.
Merged field commands retain the oldest before-state and latest after-state.
These are detached copies: running a policy later cannot mutate the history's
saved state. A configuration change starts new runtime state, rather than trying
to transplant incompatible retry counters, delegates or private custom fields.

Play snapshots preserve supported cached policies, including custom Policy
subclasses and their private state, through Python `deepcopy`. Stop repeatedly
restores that edit state, entity/store order and RNG. Policies containing
uncopyable objects cannot promise restoration: snapshot capture fails before
entering Preview. A custom `__deepcopy__` must actually detach mutable state;
external files, threads, sockets and process side effects cannot be rewound.
Uncopyable general resources retain the existing explicit shared-resource limit.
Fingerprints exclude runtime caches, so decision-level checks are required.

Examples:

- A warmed RandomWalk(step=0) edited to step=2 must request a move of length 2
  on the next decision. The reproduced baseline instead requested length 0.
- A GoTo policy's retry tick survives an unrelated Appearance edit and Stop,
  but changing its destination starts a fresh navigation policy.
- A custom counting policy at count 7, edited to a different increment, starts
  the new policy at zero. Undo returns to count 7; redo restores the new policy's
  captured count. Repeated Play/Stop starts from the same count and RNG state.
- Saving/reopening preserves configuration, not a running count or cached path.

Baseline reproduction: construct Brain.of('random_walk', step=0), warm its
cache, apply SetField(params={'step': 2}), then call decide. Observed authored
step **2**, actual requested move length **0.0** before EV2-025.
