#!/usr/bin/env bash
# Launch the Qt desktop editor; relative project/scene paths use the repo root.
set -euo pipefail

project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
python_bin="$project_dir/.venv/bin/python"

if [[ ! -x "$python_bin" ]]; then
    printf '%s\n' \
        "Missing project Python environment: $python_bin" \
        'Create it with: python3 -m venv .venv' \
        "Then install Qt support: .venv/bin/python -m pip install -e '.[desktop]'" >&2
    exit 1
fi

# WSLg's socket can be outside XDG_RUNTIME_DIR. Keep explicit Qt platform choices.
if [[ -z "${QT_QPA_PLATFORM:-}" && -S /mnt/wslg/runtime-dir/wayland-0 ]]; then
    export QT_QPA_PLATFORM=wayland
    export WAYLAND_DISPLAY=/mnt/wslg/runtime-dir/wayland-0
fi

cd -- "$project_dir"
# Debug bootstrap runs before importing simworld/NumPy/Qt, so even an import
# stall produces a useful traceback. Keep project paths as individual arguments.
editor_debug=false
editor_args=()
for editor_arg in "$@"; do
    if [[ "$editor_arg" == --debug ]]; then
        editor_debug=true
    else
        editor_args+=("$editor_arg")
    fi
done
if [[ "$editor_debug" == true ]]; then
    exec "$python_bin" -u "$project_dir/tools/desktop_startup_debug.py" "${editor_args[@]}"
fi
exec "$python_bin" -m simworld.editor.desktop "${editor_args[@]}"
